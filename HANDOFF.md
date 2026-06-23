# SpecForge-MCP — Handoff & Completion Guide

> Paste this whole file into a fresh AI chat on the **personal laptop**. It is self-contained:
> an agent with none of the prior context can finish the loose ends, test everything, and
> deploy a public demo from here.

---

## 0. TL;DR for the personal-laptop agent
The project is **fully written and committed locally** but was scaffolded on a restricted
network where `pip`, Playwright/browser downloads, Docker pulls, and the GitHub push were all
blocked. Your job:
1. Get the code onto this laptop (transfer the folder, or clone if already pushed).
2. `scripts/setup.ps1` (or `.sh`) → venv + deps + Playwright + `.env`.
3. `pytest` — proves the whole pipeline works **offline** (no keys/Docker/browser).
4. Create the GitHub repo `aman7251/specforge-mcp`, then push (rotate the old token first).
5. `make sandbox-image` and run a real forge with `VERIFIER=docker`.
6. Deploy a public demo (Hugging Face Spaces, demo mode).

Acceptance criteria in section 9.

## 1. Context & hard constraints
- **GitHub:** `aman7251` (personal, public). Repo to create: `aman7251/specforge-mcp`.
- **Per-repo git identity (never touch global):** `user.name=aman7251`,
  `user.email=ranaamansingh7251@gmail.com`.
- **Open-source / free only**, build on the personal laptop (no corporate proxy).
- **OS:** Windows (PowerShell); adapt for macOS/Linux as needed.

## 2. What the project is
An autonomous factory that turns a web app (or a recorded `.har`) into a **verified MCP
server**: discover XHR/fetch traffic → analyze into a typed spec + dependency graph → generate a
typed httpx client + MCP server + manifest → verify the tools in an isolated Docker sandbox
against a replay, self-repairing with an LLM until they pass. Full detail in
[EXPLAINER.md](EXPLAINER.md); fast review in [CHEATSHEET.md](CHEATSHEET.md).

### Current state
- Branch `main`, one or more local commits. Remote **not** created/pushed yet.
- Deps **not** installed. No live browser run, no Docker sandbox run yet.

## 3. Get the code onto this laptop
**Preferred:** copy the whole `specforge-mcp` folder over (keeps git history), then `cd` in and
`git log --oneline` to confirm.
**Alternative (if already pushed):** `git clone https://github.com/aman7251/specforge-mcp.git`.
**Last resort:** rebuild from the file manifest in section 10.

## 4. Environment setup
Python 3.11+ (3.12 recommended). First install is heavy (LangGraph, Playwright, etc.); the
Playwright step also downloads a Chromium browser.
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # Windows
# macOS/Linux:  bash scripts/setup.sh
```
This creates `.venv`, installs `requirements-dev.txt`, runs `playwright install chromium`, and
writes `.env`.

## 5. Configuration (`.env`)
- **Offline/dev (no keys, no Docker):** `VERIFIER=local`, `DEMO_MODE=0` for CLI; `DEMO_MODE=1`
  for the cached UI.
- **Isolated verification:** `VERIFIER=docker` (needs Docker running + `make sandbox-image`).
- **Self-repair (optional):** `LLM_PROVIDER=groq` + `GROQ_API_KEY=...` (free at
  console.groq.com) or `LLM_PROVIDER=ollama` (`ollama pull qwen2.5`). The deterministic pipeline
  runs without any LLM.

## 6. Testing ladder (in order)
1. **Offline tests (no keys/Docker/browser):**
   ```powershell
   pytest
   ruff check .
   ```
   Covers HAR parsing, spec/templating/dependency graph, codegen (generated code compiles),
   verification plan + fake verifier, and the full forge run end-to-end.
2. **One-shot forge from the sample (in-process verifier):**
   ```powershell
   # .env: VERIFIER=local
   python -m specforge.forge samples\sample.har
   ```
   Prints the ForgeResult; writes the bundle to `artifacts/local-test/`.
3. **Demo UI (no keys/Docker):** `.env` `DEMO_MODE=1` →
   `streamlit run specforge/ui_streamlit.py`.
4. **Isolated sandbox verification:** start Docker, `make sandbox-image`, set `VERIFIER=docker`,
   re-run the forge → tools run inside a `--network none` container.
5. **Live discovery (real site):** with Playwright installed, pass a URL instead of a `.har` to
   the forge / UI. Try a simple public app first.
6. **Full stack:** start Redis (`docker run -p 6379:6379 redis:7-alpine`), then
   `scripts\run_local.ps1` (API + worker + UI), or `docker compose up --build`.

## 7. Push to GitHub
Create the empty repo `aman7251/specforge-mcp` on github.com, then:
```powershell
git config user.name  "aman7251"
git config user.email "ranaamansingh7251@gmail.com"
git push -u origin main      # username = aman7251 ; password = your NEW fine-grained PAT
```
Create a fresh fine-grained PAT (Contents: Read/Write) scoped to this repo. Confirm the CI badge
goes green in the Actions tab.

## 8. Deployment
See [DEPLOY.md](DEPLOY.md). Fastest public link: a Hugging Face **Streamlit** Space with
`DEMO_MODE=1` (the entrypoint `app.py` is ready). For true isolated verification, run
`VERIFIER=docker` on a Docker-enabled VPS.

## 9. Loose-ends checklist
- [ ] Transfer/clone the repo onto this laptop.
- [ ] `scripts/setup.ps1` (or `.sh`) completes (was blocked before).
- [ ] `pytest` green; `ruff check .` clean.
- [ ] Create `aman7251/specforge-mcp` and push `main`; CI badge green.
- [ ] `make sandbox-image`; run a forge with `VERIFIER=docker` and confirm tools pass in the sandbox.
- [ ] Run a **live** discovery against a simple real app (Playwright) and forge an MCP bundle.
- [ ] (Optional) Add a Groq key and force a verification failure to watch the LLM self-repair.
- [ ] Deploy a public demo (HF Spaces demo mode) and put the URL at the top of `README.md`.
- [ ] (Stretch) 60–90s demo video; link in the README.

Already done for you (no action needed): full pipeline code, offline test suite + CI, setup/run
scripts, HF Spaces entrypoint `app.py`, sandbox Dockerfile, sample HAR + cached demo job.

## 10. Troubleshooting
- **Playwright errors / no browser:** run `playwright install chromium`. HAR import works without it.
- **`/forge` returns 503:** Redis or the arq worker isn't running. Start both, or use `DEMO_MODE=1`.
- **Docker verifier says "Docker not available":** start Docker Desktop; `make sandbox-image`.
- **Live discovery captures nothing:** the app may need login, or its calls fire on interactions;
  start from a HAR you export via the browser DevTools (Network → Save all as HAR).
- **Generated code import errors in `local` verifier:** that backend executes generated code
  in-process (dev only). Prefer `VERIFIER=docker` for untrusted targets.
- **Groq 429:** free tier rate limit; space out runs or use a smaller model.

## 11. File manifest
```
specforge/config.py        settings (provider, verifier, repair cap, limits, has_llm)
specforge/llm.py           optional OpenAI-compatible client + usage tracker
specforge/models.py        Pydantic schemas (observations, ApiSpec, ForgeResult, ...)
specforge/discovery.py     Layer 1: HAR import + Playwright live capture (+ header redaction)
specforge/spec.py          Layer 2: templating, type inference, dependency graph
specforge/codegen.py       Layer 3: client.py + mcp_server.py + manifest.json (deterministic)
specforge/replay.py        replay mock server (verification target)
specforge/verify.py        Layer 4: plan + local/fake verifier + LLM self-repair loop
specforge/sandbox.py       Docker sandbox verifier (--network none)
specforge/forge.py         LangGraph orchestrator + run_forge() + artifact writing
specforge/store.py         JSON job store
specforge/worker.py        arq worker
specforge/api.py           FastAPI (POST /forge, GET /jobs/{id}, /health)
specforge/ui_streamlit.py  Streamlit UI
app.py                     HF Spaces entrypoint
docker/sandbox.Dockerfile  minimal python+httpx sandbox image
Dockerfile, docker-compose.yml, Makefile, pyproject.toml, requirements*.txt
scripts/setup.ps1|.sh, scripts/run_local.ps1
.github/workflows/ci.yml
samples/sample.har, samples/demo_job.json
tests/                     offline suite
```

## 12. Golden rules (don't break these)
1. **Never run generated code on the host** — Docker `--network none` sandbox; local/fake are dev/test only.
2. **Redact secrets at capture**; never commit `.env`.
3. **Per-repo git identity** — never touch global config.
4. **Queue + worker** — the browser/sandbox work never runs inside an HTTP request.
5. **Deterministic pipeline must run with zero keys**; the LLM is only for repair/polish.
