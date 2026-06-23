# 🛠️ SpecForge-MCP

[![CI](https://github.com/aman7251/specforge-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/aman7251/specforge-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**An autonomous factory that turns a web app into a verified MCP server.**

Point it at a web app (or a recorded `.har`). An agent **maps the hidden API by
intercepting the app's XHR/fetch traffic** (not HTML scraping), **engineers a fully typed
Python client**, **compiles it into a Model Context Protocol (MCP) server** any AI model can
use, and **verifies the result in an isolated sandbox** until the tools actually work —
self-repairing on failure, fully unattended.

> New here? [EXPLAINER.md](EXPLAINER.md) is the deep, glossary-backed walkthrough.
> Short on time? [CHEATSHEET.md](CHEATSHEET.md) is the one-page fast review.
> Finishing/deploying on another machine? [HANDOFF.md](HANDOFF.md).

## Why it stands out

- Flips the paradigm: not "an MCP tool" but a pipeline that **manufactures** MCP tools.
- **Closed-loop, deterministic verification** — the bundle is "done" only when its tools run
  successfully in a sandbox (the 2026 principle: agents fail unless their output is verifiable).
- **Network interception**, not scraping; **dependency-aware** endpoint graph; **kernel-isolated**
  execution of generated code. No "chat-with-your-PDF" tropes.

## The four layers

```mermaid
flowchart LR
  target["Web app URL / .har"] --> d
  subgraph pipe [Forge pipeline - LangGraph]
    d["1. Discover\n(Playwright + XHR/fetch capture)"] --> a["2. Analyze\n(spec + types + dependency graph)"]
    a --> g["3. Synthesize\n(typed httpx client + MCP server + manifest)"]
    g --> v["4. Verify\n(sandbox runs the tools vs a replay)"]
    v -.->|"fail -> LLM repair"| g
  end
  v --> bundle["Verified MCP bundle"]
```

1. **Discover** — drive the site with Playwright, intercept every XHR/fetch (method, path,
   payloads, status). Or import a browser-exported `.har` (offline, deterministic).
2. **Analyze** — templatize dynamic paths (`/users/123` → `/users/{user_id}`), infer
   request/response types from sample JSON, merge duplicate calls, and build a **dependency
   graph** (endpoint B needs an id that endpoint A returns).
3. **Synthesize** — generate a typed `httpx` client, an MCP server (`FastMCP`), and a
   `manifest.json` (tools + input schemas + dependencies).
4. **Verify** — spin up the generated tools in an **isolated Docker sandbox** (`--network
   none`) against a **replay** of the recorded responses; on failure, feed logs to an LLM to
   repair the code and retry until all tools pass.

## Stack (open-source / free)

| Layer | Choice |
|---|---|
| Browser | **Playwright** (Chromium) + XHR/fetch interception |
| Orchestration | LangGraph |
| Reasoning (repair/naming, optional) | **Groq** free tier or **Ollama** (OpenAI-compatible) |
| Codegen targets | **Pydantic v2**, **httpx** |
| MCP | official **MCP Python SDK** (`mcp` / `FastMCP`) |
| Sandbox | **Docker** (`--network none`); local + fake backends for dev/CI |
| API / queue / UI | FastAPI + Redis + `arq` + Streamlit |

## Quickstart

One-command setup (venv + deps + Playwright + `.env`):
```bash
bash scripts/setup.sh                                   # macOS / Linux
# Windows: powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

### Forge from the sample (no keys, no Docker) — one shot
```bash
# .env: VERIFIER=local  (in-process; dev only)
python -m specforge.forge samples/sample.har
```

### Demo UI (zero keys/Docker)
```bash
cp .env.example .env     # set DEMO_MODE=1
streamlit run specforge/ui_streamlit.py
```

### Full stack
```bash
cp .env.example .env     # set GROQ_API_KEY for self-repair; VERIFIER=local in compose
docker compose up --build
# UI http://localhost:8501 · API docs http://localhost:8000/docs
```

## Testing
```bash
pip install -r requirements-dev.txt
pytest          # fully offline (sample HAR + deterministic codegen + fake verifier)
ruff check .
```
CI runs lint + tests on every push.

## Safety model
- **Never run generated code on the host.** The default verifier runs it in a throwaway
  Docker container with `--network none`. `VERIFIER=local` (in-process) is dev-only and clearly
  flagged. Tests use a fake verifier.
- **No secrets leak:** sensitive request headers (Authorization/Cookie/etc.) are redacted at
  capture time; `.env` is gitignored.

## Project layout
```
specforge/
  discovery.py   Layer 1: HAR import + Playwright live capture
  spec.py        Layer 2: templating, type inference, dependency graph
  codegen.py     Layer 3: client.py + mcp_server.py + manifest.json
  replay.py      replay mock server (verification target)
  verify.py      Layer 4: local/fake verifier + LLM self-repair loop
  sandbox.py     Docker sandbox verifier (--network none)
  forge.py       LangGraph orchestrator + run_forge()
  api.py worker.py store.py   FastAPI + arq + JSON job store
  ui_streamlit.py             UI
samples/         sample.har + cached demo_job.json
tests/           offline test suite
```

See [DEPLOY.md](DEPLOY.md) for hosting. License: MIT.
