# SpecForge-MCP — One-Page Cheat Sheet

> Fast review before a demo or interview. Full detail in [EXPLAINER.md](EXPLAINER.md).

## 30-second pitch
An autonomous factory that turns a web app (or a recorded `.har`) into a **verified MCP
server**. It drives the app with a headless browser, **intercepts the XHR/fetch API traffic**,
reverse-engineers a **typed API spec + dependency graph**, generates a typed `httpx` client +
an **MCP server** + `manifest.json`, then **runs the tools in an isolated Docker sandbox** vs a
replay of the real responses — **self-repairing with an LLM** until they pass. Standout:
**deterministic, closed-loop verification** (agents fail unless their output is verifiable).

## The pipeline (memorize this)
`discover -> analyze -> generate -> verify --(fail -> LLM repair)--> generate`

| Layer | Does | Output |
|---|---|---|
| Discover | Playwright intercepts XHR/fetch (or import `.har`) | `EndpointObservation`s |
| Analyze | path templating + type inference + dependency graph | `ApiSpec` |
| Synthesize | deterministic codegen | client.py + mcp_server.py + manifest.json |
| Verify | run tools in sandbox vs replay; self-repair | `VerificationResult` (pass/iters) |

## Architecture in one line
`Streamlit -> FastAPI (enqueue) -> Redis -> arq worker -> LangGraph forge -> jobs/*.json + artifacts/`
Browser + sandbox are slow/risky → kept off the HTTP path and isolated.

## Stack (open-source / free)
Playwright (XHR/fetch capture) · LangGraph · deterministic codegen → Pydantic v2 + httpx · MCP
Python SDK (`FastMCP`) · Docker `--network none` sandbox · Groq/Ollama (optional, repair only) ·
FastAPI + Redis + arq + Streamlit · pytest + ruff + CI.

## Key facts to remember
- Verifier backends: **docker** (isolated, default) · **local** (in-process, dev) · **fake** (tests).
- Path templating: `/users/123` → `/users/{user_id}`; op id `get_api_users_by_user_id`.
- Dependency edge: B needs a path param that A's response produces (field-name match + `_id`→`id`).
- LLM is **optional** — deterministic pipeline runs with no keys.
- Verification target = **replay** of recorded responses (deterministic, offline).
- `MAX_REPAIR_ITERS` caps the self-correction loop.

## Security model (say this)
1. **Never run generated code on the host** → throwaway Docker container, **`--network none`**,
   CPU/mem caps, only an in-container replay to call.
2. **Header redaction** at capture (Authorization/Cookie → `<redacted>`); `.env` gitignored.

## Run it (personal laptop)
```bash
bash scripts/setup.sh                        # or scripts\setup.ps1 (Windows)
pytest                                        # offline: HAR + codegen + fake verifier
python -m specforge.forge samples/sample.har  # one-shot (set VERIFIER=local)
# DEMO_MODE=1 -> streamlit run specforge/ui_streamlit.py   (no keys/Docker)
docker compose up --build                     # full stack
```

## Why it stands out
1. Doesn't build *a* tool — **manufactures verified MCP tools**.
2. **Closed-loop deterministic verification** + LLM self-repair.
3. **Network interception** (not scraping) + **dependency-aware** spec.
4. **Kernel-isolated** execution of untrusted generated code.

## Top trade-offs
- Deterministic codegen > full-LLM codegen → reproducible & verifiable.
- Replay verification → deterministic, but contract-level (not live semantics).
- HAR import alongside live crawl → offline demos/tests.
- Dependency detection is a heuristic (future: value-flow/LLM-assisted).

## What's next
Auth/stateful journeys · value-flow dependency tracing · gVisor isolation · ColBERT over large
logs · MinIO bundle registry · multi-page discovery.

## Sibling project
**DeepResearch** (multi-agent research + fact-checking verifier) is the *other* project; this
one is the MCP tool factory.
