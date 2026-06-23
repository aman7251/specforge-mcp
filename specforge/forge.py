"""The forge orchestrator — a LangGraph loop tying the four layers together.

  discover -> analyze -> generate -> verify (with self-repair inside)

Discovery captures traffic; analyze builds the typed spec + dependency graph; generate
emits the MCP bundle; verify runs the tools in a sandbox against a replay of the real
responses and self-repairs until they pass (or we hit the iteration cap).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, StateGraph

from specforge.codegen import generate_bundle
from specforge.config import Settings, get_settings
from specforge.discovery import discover_live, from_har
from specforge.llm import LLMClient
from specforge.models import ApiSpec, EndpointObservation, ForgeResult, ForgeStatus, VerificationResult
from specforge.spec import build_spec
from specforge.verify import forge_verify


class ForgeState(TypedDict, total=False):
    target: str
    title: str
    observations: list[dict]
    spec: dict
    bundle: dict
    verification: dict
    log: list[str]
    _settings: Settings
    _llm: LLMClient
    _emit: Callable[[str], None]


def _log(state: ForgeState, msg: str) -> None:
    state.setdefault("log", []).append(msg)
    emit = state.get("_emit")
    if emit:
        emit(msg)


def discover_node(state: ForgeState) -> ForgeState:
    settings = state["_settings"]
    target = state["target"]
    if target.endswith(".har") or Path(target).exists():
        _log(state, f"Discovery: importing recorded traffic from {target}...")
        obs = from_har(target)
    else:
        _log(state, f"Discovery: driving the browser at {target} and intercepting XHR/fetch...")
        obs = discover_live(target, settings)
    _log(state, f"Discovery: captured {len(obs)} API calls.")
    return {"observations": [o.model_dump() for o in obs]}


def analyze_node(state: ForgeState) -> ForgeState:
    _log(state, "Analyze: building the typed API spec + dependency graph...")
    obs = [EndpointObservation(**o) for o in state["observations"]]
    spec = build_spec(obs, title=state.get("title", "Discovered API"))
    deps = sum(len(e.depends_on) for e in spec.endpoints)
    _log(state, f"Analyze: {len(spec.endpoints)} endpoints, {deps} dependency edges.")
    return {"spec": spec.model_dump()}


def generate_node(state: ForgeState) -> ForgeState:
    _log(state, "Synthesize: generating typed client + MCP server + manifest...")
    spec = ApiSpec(**state["spec"])
    bundle = generate_bundle(spec)
    _log(state, f"Synthesize: produced {len(bundle)} files.")
    return {"bundle": bundle}


def verify_node(state: ForgeState) -> ForgeState:
    settings = state["_settings"]
    _log(state, f"Verify: running tools in the '{settings.verifier}' sandbox against the replay...")
    spec = ApiSpec(**state["spec"])
    obs = [EndpointObservation(**o) for o in state["observations"]]
    bundle, result = forge_verify(
        spec, state["bundle"], obs, settings=settings, llm=state.get("_llm"), emit=state.get("_emit")
    )
    _log(state, f"Verify: {result.passed_tools}/{result.total_tools} tools passed (passed={result.passed}).")
    return {"bundle": bundle, "verification": result.model_dump()}


def build_graph():
    g = StateGraph(ForgeState)
    g.add_node("discover", discover_node)
    g.add_node("analyze", analyze_node)
    g.add_node("generate", generate_node)
    g.add_node("verify", verify_node)
    g.set_entry_point("discover")
    g.add_edge("discover", "analyze")
    g.add_edge("analyze", "generate")
    g.add_edge("generate", "verify")
    g.add_edge("verify", END)
    return g.compile()


def run_forge(
    target: str,
    job_id: str,
    title: str = "Discovered API",
    settings: Settings | None = None,
    emit: Callable[[str], None] | None = None,
) -> ForgeResult:
    settings = settings or get_settings()
    llm = LLMClient(settings=settings)
    graph = build_graph()

    initial: ForgeState = {
        "target": target,
        "title": title,
        "_settings": settings,
        "_llm": llm,
        "_emit": emit,
        "log": [],
    }
    try:
        final: dict[str, Any] = graph.invoke(initial, config={"recursion_limit": 25})
    except Exception as exc:  # noqa: BLE001
        return ForgeResult(job_id=job_id, status=ForgeStatus.error, target=target, error=f"{type(exc).__name__}: {exc}")

    spec = ApiSpec(**final["spec"]) if final.get("spec") else None
    verification = VerificationResult(**final["verification"]) if final.get("verification") else None
    result = ForgeResult(
        job_id=job_id,
        status=ForgeStatus.done,
        target=target,
        api_spec=spec,
        files=final.get("bundle", {}),
        verification=verification,
        usage=llm.tracker.as_dict(),
        log=final.get("log", []),
    )
    _write_artifacts(result, settings)
    return result


def _write_artifacts(result: ForgeResult, settings: Settings) -> None:
    if not result.files:
        return
    out = Path(settings.artifacts_dir) / result.job_id
    out.mkdir(parents=True, exist_ok=True)
    for name, content in result.files.items():
        (out / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":  # manual smoke run: python -m specforge.forge sample.har
    import sys

    tgt = sys.argv[1] if len(sys.argv) > 1 else "samples/sample.har"
    os.environ.setdefault("VERIFIER", "local")
    res = run_forge(tgt, job_id="local-test", settings=Settings(verifier="local"))
    print(json.dumps(res.model_dump(), indent=2, default=str)[:4000])
