"""Streamlit UI for SpecForge-MCP.

Run:  streamlit run specforge/ui_streamlit.py
Submit a target (URL or a .har file path); watch discovery -> analyze -> synthesize ->
verify; inspect discovered endpoints, the dependency graph, the generated MCP bundle, and
the sandbox verification result. DEMO_MODE=1 loads a cached job with no keys/Docker.
"""
from __future__ import annotations

import time
from pathlib import Path

import httpx
import streamlit as st

from specforge.config import get_settings
from specforge.models import ForgeResult

settings = get_settings()
DEMO_PATH = Path(__file__).resolve().parent.parent / "samples" / "demo_job.json"

st.set_page_config(page_title="SpecForge-MCP", page_icon="🛠️", layout="wide")


def load_demo() -> ForgeResult:
    return ForgeResult.model_validate_json(DEMO_PATH.read_text(encoding="utf-8"))


def submit_and_poll(target: str, title: str, placeholder) -> ForgeResult | None:
    base = settings.api_base_url
    try:
        resp = httpx.post(f"{base}/forge", json={"target": target, "title": title}, timeout=30)
        resp.raise_for_status()
        job_id = resp.json()["job_id"]
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not reach the API at {base}: {exc}\n\nStart the API + worker, or enable DEMO_MODE.")
        return None

    for _ in range(300):
        try:
            r = httpx.get(f"{base}/jobs/{job_id}", timeout=15)
            result = ForgeResult.model_validate(r.json())
        except Exception:  # noqa: BLE001
            time.sleep(2)
            continue
        with placeholder.container():
            st.caption(f"Status: **{result.status}** · job `{job_id}`")
            if result.log:
                st.code("\n".join(result.log[-14:]), language="text")
        if result.status in ("done", "error"):
            return result
        time.sleep(2)
    st.warning("Timed out waiting for the job.")
    return None


def render_result(result: ForgeResult) -> None:
    if result.status == "error":
        st.error(f"Forge failed: {result.error}")
        return

    v = result.verification
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Endpoints", result.num_endpoints)
    m2.metric("Tools verified", f"{(v.passed_tools if v else 0)}/{(v.total_tools if v else 0)}")
    m3.metric("Verification", "PASS" if (v and v.passed) else "FAIL")
    m4.metric("Repair iters", v.iterations if v else 0)

    left, right = st.columns([3, 2])

    with left:
        st.subheader("Discovered endpoints")
        if result.api_spec:
            for ep in result.api_spec.endpoints:
                deps = (" — depends on: " + ", ".join(ep.depends_on)) if ep.depends_on else ""
                st.markdown(f"`{ep.method} {ep.path_template}` → **{ep.operation_id}**{deps}")

        st.subheader("Generated MCP bundle")
        for name, content in result.files.items():
            lang = "json" if name.endswith(".json") else ("python" if name.endswith(".py") else "text")
            with st.expander(name):
                st.code(content, language=lang)

    with right:
        st.subheader("Sandbox verification")
        if v:
            if v.passed:
                st.success(f"{v.passed_tools}/{v.total_tools} tools passed in the '{v.backend}' sandbox.")
            else:
                st.error(f"{v.passed_tools}/{v.total_tools} passed. Failures:")
                for f in v.failures:
                    st.caption(f"- {f}")
            st.caption(f"pass rate: {v.pass_rate:.0%} · iterations: {v.iterations}")

        u = result.usage or {}
        st.subheader("LLM usage (repair only)")
        st.metric("Tokens", f"{u.get('total_tokens', 0):,}")
        st.caption(f"${u.get('cost_usd', 0):.4f} · {u.get('calls', 0)} calls")


def main() -> None:
    st.title("🛠️ SpecForge-MCP")
    st.caption(
        "Point it at a web app (or a recorded .har). It maps the hidden API by intercepting "
        "network calls, generates a typed MCP server, and verifies the tools in a sandbox until "
        "they pass."
    )

    with st.sidebar:
        st.header("Settings")
        st.write(f"Verifier: **{settings.verifier}**")
        st.write(f"Provider: **{settings.llm_provider}**")
        st.write(f"Demo mode: **{'on' if settings.demo_mode else 'off'}**")
        if settings.demo_mode:
            st.info("Demo mode serves a cached forge run. Set DEMO_MODE=0 for live forging.")

    default_target = "samples/sample.har"
    target = st.text_input("Target URL or .har path", value=default_target)
    title = st.text_input("API title", value="Discovered API")
    go = st.button("Forge MCP server", type="primary")

    placeholder = st.empty()

    if go and target.strip():
        if settings.demo_mode:
            with st.spinner("Loading cached demo job..."):
                time.sleep(0.6)
            render_result(load_demo())
        else:
            result = submit_and_poll(target.strip(), title.strip() or "Discovered API", placeholder)
            if result:
                render_result(result)
    elif settings.demo_mode:
        st.divider()
        st.caption("Preview of a cached forge run:")
        render_result(load_demo())


if __name__ == "__main__":
    main()
