"""Isolated Docker sandbox verifier.

CRITICAL SECURITY RULE: never execute LLM-/auto-generated code on the host. This
backend runs the generated client inside a throwaway container with `--network none`
(no host or internet access; only in-container loopback to the replay server). It
needs a prebuilt image with httpx so the run itself requires no network.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from specforge.models import ApiSpec, EndpointObservation, VerificationResult
from specforge.verify import build_plan

_IMAGE = "specforge-sandbox:latest"
_DOCKERFILE = Path("docker/sandbox.Dockerfile")

_RUNNER_SRC = r'''
import json, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

obs = json.load(open("observations.json"))
plan = json.load(open("verify_plan.json"))

exact = {}
for o in obs:
    exact[(o["method"], o["path"])] = (o.get("status") or 200, o.get("response_body"))

class H(BaseHTTPRequestHandler):
    def _handle(self):
        path = urlparse(self.path).path
        status, body = exact.get((self.command, path), (404, {"error": "not recorded"}))
        data = json.dumps(body).encode()
        self.send_response(status or 200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def log_message(self, *a):
        pass
    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

srv = ThreadingHTTPServer(("127.0.0.1", 8099), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()

sys.path.insert(0, ".")
import client
c = client.Client(base_url="http://127.0.0.1:8099")
passed, failures = 0, []
for call in plan:
    op = call["op_id"]
    try:
        getattr(c, op)(**call["kwargs"])
        passed += 1
    except Exception as e:
        failures.append(op + ": " + type(e).__name__ + ": " + str(e))
print("RESULT " + json.dumps({"passed": passed, "total": len(plan), "failures": failures}))
'''


def _docker_available() -> bool:
    try:
        subprocess.run(["docker", "version"], capture_output=True, timeout=20, check=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def _ensure_image() -> bool:
    inspect = subprocess.run(["docker", "image", "inspect", _IMAGE], capture_output=True)
    if inspect.returncode == 0:
        return True
    if not _DOCKERFILE.exists():
        return False
    build = subprocess.run(
        ["docker", "build", "-t", _IMAGE, "-f", str(_DOCKERFILE), "."],
        capture_output=True,
        text=True,
        timeout=600,
    )
    return build.returncode == 0


class DockerVerifier:
    backend = "docker"

    def verify(self, bundle: dict[str, str], spec: ApiSpec, observations: list[EndpointObservation]) -> VerificationResult:
        plan = build_plan(spec)
        total = len(plan)

        if not _docker_available():
            return VerificationResult(
                passed=False, total_tools=total, backend=self.backend,
                failures=["Docker is not available. Start Docker, or set VERIFIER=local for dev."],
                log=["Docker unavailable."],
            )
        if not _ensure_image():
            return VerificationResult(
                passed=False, total_tools=total, backend=self.backend,
                failures=[f"Could not find/build the sandbox image {_IMAGE} (need docker/sandbox.Dockerfile)."],
                log=["Sandbox image missing."],
            )

        tmp = Path(tempfile.mkdtemp(prefix="specforge_sbx_"))
        (tmp / "client.py").write_text(bundle["client.py"], encoding="utf-8")
        (tmp / "runner.py").write_text(_RUNNER_SRC, encoding="utf-8")
        (tmp / "observations.json").write_text(
            json.dumps([o.model_dump() for o in observations]), encoding="utf-8"
        )
        (tmp / "verify_plan.json").write_text(json.dumps(plan), encoding="utf-8")

        proc = subprocess.run(
            [
                "docker", "run", "--rm", "--network", "none",
                "--cpus", "1", "--memory", "512m",
                "-v", f"{tmp}:/work", "-w", "/work",
                _IMAGE, "python", "runner.py",
            ],
            capture_output=True, text=True, timeout=180,
        )

        summary = None
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                try:
                    summary = json.loads(line[len("RESULT "):])
                except json.JSONDecodeError:
                    summary = None
        if summary is None:
            return VerificationResult(
                passed=False, total_tools=total, backend=self.backend,
                failures=[f"Sandbox produced no result. stderr: {proc.stderr[-500:]}"],
                log=["Sandbox run failed."],
            )

        passed = int(summary.get("passed", 0))
        return VerificationResult(
            passed=(total > 0 and passed == total),
            iterations=1,
            total_tools=total,
            passed_tools=passed,
            failures=list(summary.get("failures", [])),
            backend=self.backend,
            log=[f"Docker sandbox (--network none): {passed}/{total} tools succeeded."],
        )
