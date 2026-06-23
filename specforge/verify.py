"""Layer 4 — Execution / verification (+ self-repair).

Run the generated client's tools against the replay mock and check they succeed. If
they don't and an LLM is configured, ask it to repair the generated code and retry,
up to `max_repair_iters`. This is the closed-loop, deterministic-verification core:
the bundle is only "done" when its tools actually execute successfully.

Backends:
  * "local"  — run in-process (fast; NOT isolated; dev only).
  * "docker" — run inside an isolated container (see sandbox.py).
  * "fake"   — canned result for tests.
"""
from __future__ import annotations

import importlib
import sys
import tempfile
from pathlib import Path
from typing import Callable

from specforge.config import Settings, get_settings
from specforge.llm import LLMClient
from specforge.models import ApiSpec, EndpointObservation, VerificationResult

_BODY_METHODS = {"POST", "PUT", "PATCH"}


def build_plan(spec: ApiSpec) -> list[dict]:
    """For each endpoint, concrete kwargs to call its client method with."""
    plan: list[dict] = []
    for ep in spec.endpoints:
        kwargs: dict = {}
        for p in ep.params:
            if p.location == "path":
                kwargs[p.name] = p.example if p.example is not None else (1 if p.type == "int" else "1")
        if ep.request_schema is not None and ep.method in _BODY_METHODS:
            kwargs["body"] = {}
        plan.append({"op_id": ep.operation_id, "kwargs": kwargs})
    return plan


def _load_client(client_src: str, base_url: str):
    tmp = Path(tempfile.mkdtemp(prefix="specforge_"))
    (tmp / "client.py").write_text(client_src, encoding="utf-8")
    sys.path.insert(0, str(tmp))
    sys.modules.pop("client", None)
    mod = importlib.import_module("client")
    return mod.Client(base_url=base_url)


class LocalVerifier:
    backend = "local"

    def verify(self, bundle: dict[str, str], spec: ApiSpec, observations: list[EndpointObservation]) -> VerificationResult:
        from specforge.replay import serve_replay

        plan = build_plan(spec)
        failures: list[str] = []
        passed = 0
        with serve_replay(observations) as base_url:
            client = _load_client(bundle["client.py"], base_url)
            for call in plan:
                op = call["op_id"]
                try:
                    getattr(client, op)(**call["kwargs"])
                    passed += 1
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{op}: {type(exc).__name__}: {exc}")
            client.close()
        total = len(plan)
        return VerificationResult(
            passed=(total > 0 and passed == total),
            iterations=1,
            total_tools=total,
            passed_tools=passed,
            failures=failures,
            backend=self.backend,
            log=[f"Local verify: {passed}/{total} tools succeeded against the replay server."],
        )


class FakeVerifier:
    backend = "fake"

    def __init__(self, passed: bool = True):
        self._passed = passed

    def verify(self, bundle: dict[str, str], spec: ApiSpec, observations: list[EndpointObservation]) -> VerificationResult:
        total = len(spec.endpoints)
        return VerificationResult(
            passed=self._passed and total > 0,
            iterations=1,
            total_tools=total,
            passed_tools=total if self._passed else 0,
            failures=[] if self._passed else ["fake failure"],
            backend=self.backend,
            log=["Fake verifier."],
        )


def get_verifier(settings: Settings):
    if settings.verifier == "fake":
        return FakeVerifier()
    if settings.verifier == "local":
        return LocalVerifier()
    from specforge.sandbox import DockerVerifier

    return DockerVerifier()


def _llm_repair(bundle: dict[str, str], result: VerificationResult, llm: LLMClient) -> dict[str, str]:
    system = (
        "You are a senior Python engineer. The following auto-generated httpx client failed "
        "verification. Fix ONLY client.py so the failing calls succeed. Keep the public method "
        "names identical. Return STRICT JSON: {\"client.py\": \"<full corrected file>\"}."
    )
    user = (
        "FAILURES:\n" + "\n".join(result.failures[:20]) + "\n\n"
        "CURRENT client.py:\n" + bundle.get("client.py", "")
    )
    data = llm.chat_json([{"role": "system", "content": system}, {"role": "user", "content": user}], node="repair")
    if isinstance(data, dict) and isinstance(data.get("client.py"), str) and "class Client" in data["client.py"]:
        bundle = {**bundle, "client.py": data["client.py"]}
    return bundle


def forge_verify(
    spec: ApiSpec,
    bundle: dict[str, str],
    observations: list[EndpointObservation],
    settings: Settings | None = None,
    llm: LLMClient | None = None,
    emit: Callable[[str], None] | None = None,
) -> tuple[dict[str, str], VerificationResult]:
    """Verify the bundle, self-repairing with the LLM until it passes or we give up."""
    settings = settings or get_settings()
    verifier = get_verifier(settings)

    result = verifier.verify(bundle, spec, observations)
    iters = 1
    while not result.passed and settings.has_llm and iters < settings.max_repair_iters:
        if emit:
            emit(f"Verify: {result.passed_tools}/{result.total_tools} passed; LLM repair attempt {iters}...")
        llm = llm or LLMClient(settings=settings)
        bundle = _llm_repair(bundle, result, llm)
        result = verifier.verify(bundle, spec, observations)
        iters += 1
        result.iterations = iters
    return bundle, result
