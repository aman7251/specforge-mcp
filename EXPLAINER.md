# SpecForge-MCP — The Complete Explainer

> A deep, self-contained walkthrough of **what this project is, what it does, how it is
> built, and why every decision was made** — with every technical term defined, so you can
> explain and defend any part of it.

---

## Table of contents
1. [One-paragraph pitch](#1-one-paragraph-pitch)
2. [The problem it solves](#2-the-problem-it-solves)
3. [Glossary — every term, plainly explained](#3-glossary)
4. [High-level architecture](#4-high-level-architecture)
5. [The job lifecycle (end to end)](#5-the-job-lifecycle-end-to-end)
6. [The four layers in depth](#6-the-four-layers-in-depth)
7. [File-by-file code walkthrough](#7-file-by-file-code-walkthrough)
8. [The data model](#8-the-data-model)
9. [Verification & the self-repair loop](#9-verification--the-self-repair-loop)
10. [The security model (sandboxing)](#10-the-security-model-sandboxing)
11. [Testing strategy](#11-testing-strategy)
12. [Key design decisions & trade-offs](#12-key-design-decisions--trade-offs)
13. [Limitations & future work](#13-limitations--future-work)
14. [A fully worked example](#14-a-fully-worked-example)
15. [Anticipated Q&A (interview defense)](#15-anticipated-qa)

---

## 1. One-paragraph pitch

**SpecForge-MCP is an autonomous factory that turns a live web app into a verified MCP
server.** You give it a URL (or a recorded `.har` file of browser traffic). It drives the app
like a user with a headless browser, **intercepts the underlying XHR/fetch network calls** the
app makes to its backend, **reverse-engineers a typed API specification** (including which
endpoints depend on each other), **generates a fully typed Python client plus a Model Context
Protocol (MCP) server** that exposes each endpoint as an AI-callable tool, and then **runs
those tools inside an isolated Docker sandbox against a faithful replay of the real responses**
— **self-correcting with an LLM** until every tool works. The result is a ready-to-use MCP
bundle, produced unattended. The standout idea: a pipeline that **manufactures verified tools**,
with **deterministic verification** as the gate.

---

## 2. The problem it solves

Lots of valuable apps (internal dashboards, portals) have **no public API** — only a UI that
talks to a private backend. To let an AI assistant use such an app, someone normally has to:
read network logs by hand, write a client, wrap it as tools, and test it. That's slow,
error-prone, and stale the moment the app changes.

SpecForge automates that whole path and, crucially, **doesn't trust the LLM's output** — it
**verifies** the generated tools actually run before declaring success. This reflects the 2026
reality that *agents fail unless their output is verifiable*. Instead of "here's some code the
model wrote, hope it works," it's "here's code that **provably executed** against the recorded
behavior of the app."

---

## 3. Glossary

### Web / networking
- **XHR / fetch:** the two browser mechanisms a web page uses to call its backend in the
  background (the JSON traffic behind a UI). We capture these, not the HTML.
- **Network interception:** programmatically observing those requests/responses as the page
  runs — method, URL, headers, body, status.
- **Endpoint:** one backend operation, e.g. `GET /api/users/{id}`.
- **Path parameter:** a variable part of a URL path (`{id}` in `/users/{id}`).
- **Query parameter:** key/values after `?` (e.g. `?page=1`).
- **Request/response body:** the JSON sent/received.
- **HAR (HTTP Archive):** a standard JSON file a browser can export containing all the
  requests/responses of a session. We can import one for fully offline, deterministic runs.
- **Path templating:** collapsing concrete paths into a pattern — `/users/123` and `/users/9`
  both become `/users/{user_id}`.

### AI / protocol
- **LLM (Large Language Model):** used here *optionally* for nicer tool names and for
  **self-repair** when verification fails. The core pipeline is deterministic and runs without one.
- **MCP (Model Context Protocol):** an open standard for exposing **tools, resources, and
  prompts** to AI models in a uniform way. An "MCP server" is a process that advertises tools an
  AI client can call. This project *generates* MCP servers.
- **FastMCP:** the high-level class in the official MCP Python SDK for declaring tools with a
  decorator (`@mcp.tool()`).
- **Manifest:** `manifest.json` — a machine-readable description of the server's tools and their
  input schemas (and the discovered dependency edges).
- **Tool:** one callable function exposed to the AI (here, one per discovered endpoint).
- **Self-repair / closed loop:** when verification fails, feed the error back to the LLM to fix
  the code, then re-verify — iterating until it passes or a cap is hit.

### Codegen / typing
- **Codegen (code generation):** programmatically writing source code (here, the client + MCP
  server) from the spec. Ours is **deterministic** (template-based), so output is reproducible.
- **Type inference:** deducing types (string/integer/array/object…) from example JSON values.
- **Pydantic v2:** a Python library for typed, validated data models. Used for all internal
  schemas and as a codegen target concept.
- **httpx:** a modern Python HTTP client; the generated client uses it to call the API.
- **Dependency graph:** a map of which endpoints need data produced by others (e.g. `GET
  /users/{id}` needs an `id` that `GET /users` returns). Built deterministically by matching
  needed path params to producers' response fields.

### Orchestration / infra
- **LangGraph:** library to express the pipeline as a graph/state machine (nodes = stages,
  edges = transitions). Our nodes: discover → analyze → generate → verify.
- **State machine / node / edge:** the workflow model; a node is a stage function, an edge is a
  transition; the shared `ForgeState` dict carries data between them.
- **Playwright:** a browser automation library; we use it headless to load pages, click links,
  and capture network traffic via its `response`/`request` events.
- **Headless browser:** a real browser engine (Chromium) running without a visible window.
- **FastAPI / Redis / arq / Streamlit:** web API / queue store / background worker / UI —
  same roles as in any queue-backed web app (the long forge job runs in the worker, not in the
  HTTP request).
- **Replay mock server:** a tiny server we stand up that returns the *recorded* responses for
  each method+path, so verification has a deterministic target without touching the real app.

### Sandboxing / security
- **Sandbox:** an isolated environment to run untrusted code safely.
- **Docker container:** a lightweight isolated process environment. We run generated code in a
  throwaway container.
- **`--network none`:** a Docker flag that gives the container **no network** (no internet, no
  host access) — only its internal loopback, which is enough for the client to talk to the
  in-container replay server. This contains any malicious/buggy generated code.
- **gVisor / runsc:** an optional extra kernel-level isolation layer (future work).
- **Header redaction:** replacing secret request headers (Authorization, Cookie, …) with
  `<redacted>` at capture time so nothing sensitive ends up in artifacts.

### Quality / ops
- **Deterministic verification:** checking behavior with a reproducible oracle (the replay),
  not a vibe check.
- **Pass rate / iterations:** fraction of tools that succeeded; how many repair rounds were
  needed.
- **Observability:** tokens/cost/latency of the (optional) LLM repair, plus an activity log.
- **Demo mode:** `DEMO_MODE=1` serves a cached forge run so the UI works with no keys/Docker.
- **CI / pytest / fixture / fake:** automated checks; the test framework; reusable setup;
  stand-ins (fake verifier) so tests run offline.

---

## 4. High-level architecture

```mermaid
flowchart LR
  User(("User")) --> UI["Streamlit UI"]
  UI -->|"POST /forge"| API["FastAPI"]
  UI -->|"GET /jobs/{id} (poll)"| API
  API -->|"enqueue"| Redis[("Redis")]
  Redis --> Worker["arq worker"]
  Worker --> Loop["LangGraph forge loop"]
  Worker -->|"status + result"| Store[("jobs/*.json")]
  Worker -->|"bundle files"| Art[("artifacts/<job>/")]
  API -->|"read"| Store

  subgraph loop [discover -> analyze -> generate -> verify]
    direction LR
    discover --> analyze --> generate --> verify
    verify -.->|"fail -> LLM repair"| generate
  end

  discover --> Browser["Playwright / HAR"]
  verify --> Sandbox["Docker sandbox + replay"]
```

Same three-plane shape as a robust web system: a **fast web plane** (UI ↔ API), a **slow work
plane** (Redis → worker → LangGraph), and **external/dangerous bits** (the browser and the
sandbox) kept off the request path and isolated.

---

## 5. The job lifecycle (end to end)

```mermaid
sequenceDiagram
  participant U as UI
  participant A as FastAPI
  participant Q as Redis
  participant W as arq worker
  participant G as Forge loop
  participant S as jobs/*.json

  U->>A: POST /forge {target}
  A->>S: create job (queued)
  A->>Q: enqueue forge_job(job_id, target)
  A-->>U: {job_id, queued}
  loop poll every 2s
    U->>A: GET /jobs/{id}
    A-->>U: status + log (+ result when done)
  end
  Q->>W: deliver job
  W->>G: run_forge() in a thread
  G->>G: discover -> analyze -> generate -> verify(+repair)
  G-->>W: ForgeResult (spec, files, verification)
  W->>S: status=done + result + write artifacts/
```

---

## 6. The four layers in depth

The pipeline is a LangGraph `StateGraph` in [specforge/forge.py](specforge/forge.py); the shared
state `ForgeState` carries `target`, `observations`, `spec`, `bundle`, `verification`, `log`.

### Layer 1 — Discover ([discovery.py](specforge/discovery.py))
- **Goal:** capture the app's real backend traffic.
- **Two sources:**
  - `from_har(path)` — parse a browser-exported `.har`, keep only API-ish entries (XHR/fetch or
    JSON content-type), and build `EndpointObservation`s. Deterministic and offline → ideal for
    demos, tests, and reproducibility.
  - `discover_live(url)` — Playwright launches headless Chromium, attaches a `response` handler
    that records every `xhr`/`fetch` call, navigates to the URL, then shallow-crawls a few
    same-origin links to trigger more API calls.
- **Safety:** sensitive headers (Authorization, Cookie, …) are **redacted** at capture.
- **Output:** `list[EndpointObservation]` (method, path, query, headers, request body, status,
  response body).

### Layer 2 — Analyze ([spec.py](specforge/spec.py))
- **Goal:** turn raw, repetitive observations into a clean, typed `ApiSpec`.
- **Path templating:** `templatize()` replaces id-like segments (numeric/UUID/long-hex) with
  named params, naming them from the preceding segment (`/users/123` → `/users/{user_id}`).
- **Type inference:** `infer_schema()` builds a JSON-schema-ish structure from a sample JSON
  value; `py_type()` maps it to a Python type string for codegen.
- **Merging:** observations are grouped by `(method, path_template)` into one `EndpointSpec`;
  query params are unioned; a representative sample response/request is kept.
- **Operation IDs:** `operation_id()` derives a stable method name, e.g.
  `get_api_users_by_user_id`.
- **Dependency graph:** `_attach_dependencies()` links endpoint B to A when B needs a path
  param that A's response produces (exact field-name match, or the `_id`→`id` heuristic with a
  resource-name check). This is the "composable retrieval / dependency mapping" idea, done
  deterministically.

### Layer 3 — Synthesize ([codegen.py](specforge/codegen.py))
- **Goal:** generate a self-contained MCP bundle from the spec — **deterministically** (so the
  output is reproducible and verifiable; the LLM is not in this path).
- **Files produced (`generate_bundle`):**
  - `client.py` — a typed `httpx` `Client` with one method per endpoint. Path params become
    typed positional args, request bodies become `body: dict | None`, query params become typed
    keyword args; the method builds the URL, drops `None` query values, calls `raise_for_status`,
    and returns parsed JSON.
  - `mcp_server.py` — a `FastMCP` server where each endpoint is a `@mcp.tool()` that calls the
    matching client method; base URL is overridable via `TARGET_BASE_URL`.
  - `manifest.json` — name, tools (with `inputSchema` and `depends_on`), resources, prompts.
  - `requirements.txt`, `README.md`.
- **Validity:** the generator is careful about Python identifiers and signature ordering, so the
  output always parses (tests `compile()` it).

### Layer 4 — Verify ([verify.py](specforge/verify.py) + [sandbox.py](specforge/sandbox.py))
- **Goal:** prove the generated tools actually work, and fix them if not.
- **Replay target:** [replay.py](specforge/replay.py) builds a server returning the recorded
  responses for each method+path (with a template fallback). The generated client is pointed at
  this replay — so verification needs no live access to the real app and is deterministic.
- **Plan:** `build_plan()` creates a concrete call for each endpoint using the observed example
  ids (so the reconstructed path matches a recorded response).
- **Backends:** `docker` (isolated, default), `local` (in-process; dev only), `fake` (tests).
- **Self-repair loop (`forge_verify`):** verify → if it fails *and* an LLM is configured *and*
  we're under `max_repair_iters`, ask the LLM to fix `client.py`, then re-verify. Iterate until
  pass or cap. Because codegen is deterministic and the replay mirrors reality, the happy path
  usually passes on iteration 1; the repair loop is the safety net (and the showcase of
  closed-loop verification).

---

## 7. File-by-file code walkthrough

```
specforge/
  config.py        Settings from .env: provider, verifier backend, repair cap, limits, has_llm.
  llm.py           Optional OpenAI-compatible client + UsageTracker (tokens/cost). Lazy import.
  models.py        Pydantic schemas: EndpointObservation, ParamSpec, EndpointSpec, ApiSpec,
                   VerificationResult, ForgeRequest, ForgeResult, ForgeStatus.
  discovery.py     Layer 1: from_har / from_har_dict (offline) + discover_live (Playwright).
                   Header redaction; JSON detection; same-origin shallow crawl.
  spec.py          Layer 2: infer_schema/py_type, templatize, operation_id, build_spec,
                   _attach_dependencies (dependency graph).
  codegen.py       Layer 3: generate_client/_mcp_server/_manifest/_bundle. Deterministic.
  replay.py        Replay mock server (FastAPI) + serve_replay() context manager on a free port.
  verify.py        Layer 4: build_plan, LocalVerifier, FakeVerifier, get_verifier, _llm_repair,
                   forge_verify (the self-repair loop).
  sandbox.py       DockerVerifier: ensure/build sandbox image; run generated code in a
                   `--network none` container via a self-contained runner; parse RESULT json.
  forge.py         LangGraph StateGraph (discover/analyze/generate/verify) + run_forge() +
                   artifact writing. CLI: python -m specforge.forge <target>.
  store.py         JSON job store under jobs/.
  worker.py        arq WorkerSettings + forge_job() (runs run_forge in a thread; live log emit).
  api.py           FastAPI: POST /forge, GET /jobs/{id}, GET /health; Redis pool in lifespan.
  ui_streamlit.py  UI: submit, poll, endpoint list + dependencies, generated files, verification
                   panel, LLM-usage panel; demo mode loads samples/demo_job.json.
app.py             Hugging Face Spaces entrypoint.
docker/sandbox.Dockerfile  Minimal python+httpx image for the sandbox.
samples/sample.har, samples/demo_job.json
tests/             Offline suite (sample HAR + fake verifier).
```

---

## 8. The data model

From [specforge/models.py](specforge/models.py):
- **`EndpointObservation`** — one captured call: method, url, path, query, request_headers
  (redacted), request_body, status, response_body, content_type.
- **`ParamSpec`** — name, location (`path`/`query`), python `type`, required, example.
- **`EndpointSpec`** — operation_id, method, path_template, params, request_schema,
  response_schema, sample_response, **depends_on** (list of producer operation_ids).
- **`ApiSpec`** — title, base_url, endpoints; `endpoint_graph()` returns the dependency map.
- **`VerificationResult`** — passed, iterations, total_tools, passed_tools, failures, backend,
  log; `pass_rate` property.
- **`ForgeResult`** — the whole job: status, target, api_spec, files (filename→content),
  verification, usage, log, timestamps; `num_endpoints`.

Everything is Pydantic, so it validates and serializes cleanly across the API, the store, and
the UI.

## 9. Verification & the self-repair loop

The bundle is only "done" when its tools execute successfully. Verification calls each generated
tool against the **replay** of the recorded responses. If a call raises (non-2xx, wrong path,
bad code), it's a failure. With an LLM configured, `forge_verify` enters the **repair loop**: it
sends the failing `client.py` + the error messages to the model, applies the corrected file, and
re-verifies — up to `MAX_REPAIR_ITERS`. This is the project's core: **deterministic, closed-loop
verification with automatic self-correction.**

## 10. The security model (sandboxing)

The hard rule: **never run generated code on the host.** The default `DockerVerifier`:
- builds a minimal `specforge-sandbox` image (python + httpx) once,
- writes the generated `client.py`, the recorded `observations.json`, a `verify_plan.json`, and a
  self-contained `runner.py` into a temp dir,
- runs a container with **`--network none`**, CPU/memory caps, and the temp dir mounted, where
  the runner starts an in-container replay (stdlib `http.server`) and calls the tools — fully
  isolated from the host and the internet,
- parses a `RESULT {...}` line for pass/fail.

`local` (in-process) and `fake` backends exist for dev and tests and are clearly labeled as not
isolated. Combined with **header redaction** at capture, secrets never reach artifacts and
untrusted code never touches the host.

## 11. Testing strategy

Everything runs **offline** from `samples/sample.har` with the **fake** verifier — no browser,
no Docker, no keys, no network:
- **test_discovery** — HAR parsing, path/query extraction, header redaction.
- **test_spec** — templating, operation ids, type inference, endpoint set, **dependency graph**.
- **test_codegen** — the generated `client.py`/`mcp_server.py` **compile**; manifest tools +
  required params.
- **test_verify** — plan building, fake verifier, repair loop short-circuits without an LLM.
- **test_forge** — full discover→analyze→generate→verify run end-to-end; asserts status, 4
  endpoints, verification passed, files present, and that dependencies were detected.
- **test_api** — `/health` + 404 without Redis (demo mode).
- **test_models** — `pass_rate` + demo sample round-trip.
- **CI** runs `ruff` + `pytest` with `VERIFIER=fake`.

## 12. Key design decisions & trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Deterministic codegen (LLM only for repair) | Reproducible, verifiable output; runs without keys | Less "magical" than full LLM codegen |
| Replay-based verification | Deterministic oracle; no live app access needed to prove tools | Verifies shape/contract, not live semantics |
| Docker `--network none` sandbox | Safely run untrusted generated code | Needs Docker; Dockerfile-built image |
| HAR import alongside live crawl | Offline, deterministic demos + tests | HAR must be captured once by a human |
| Dependency graph by field matching | Cheap, deterministic, explainable | Heuristic; can miss/over-link edges |
| Queue + worker (arq/Redis) | Browser + sandbox are slow; never block HTTP | More moving parts |
| Groq/Ollama optional | Repair works free in cloud or fully local | Repair needs a model; deterministic path doesn't |
| JSON job store | Simple, transparent for an MVP | Swap for a DB at scale |

## 13. Limitations & future work

- **Auth/stateful flows:** the MVP assumes recorded responses suffice; login/session handling
  and multi-step journeys are future work.
- **Dependency heuristic** can mis-link; planned: value-flow tracing / LLM-assisted linking.
- **Verification is contract-level** (replay), not live correctness against the real backend.
- **Planned:** ColBERT/late-interaction retrieval over large logs, gVisor isolation, MinIO
  artifact registry, a downloadable bundle registry, multi-page journey discovery, full 100%
  auto-verification across complex apps.

## 14. A fully worked example

**Target:** `samples/sample.har` (a recorded Users API).
1. **Discover** → 4 observations: `GET /api/users?page=1`, `GET /api/users/1`,
   `GET /api/users/1/posts`, `POST /api/users`.
2. **Analyze** → 4 endpoints: `get_api_users` (query `page`), `get_api_users_by_user_id`,
   `get_api_users_by_user_id_posts`, `post_api_users` (request body). Types inferred from the
   sample JSON. Dependency graph: the detail and posts endpoints **depend on** the listing
   endpoint (it produces the `id`).
3. **Synthesize** → `client.py` (4 typed methods), `mcp_server.py` (4 `@mcp.tool()`s),
   `manifest.json` (tools + input schemas + `depends_on`), plus `requirements.txt`/`README.md`.
4. **Verify** → a replay serves the recorded responses; the sandbox calls all 4 tools with the
   example ids → **4/4 pass**, 1 iteration, no repair needed. (Mirrors
   [samples/demo_job.json](samples/demo_job.json).)
5. **Result** → a verified MCP bundle written to `artifacts/<job>/`, shown in the UI.

## 15. Anticipated Q&A

**Q: How is this different from an OpenAPI generator?**
A: It targets apps with **no API spec at all** — it *discovers* the API from live network
traffic, infers types and **dependencies**, and, crucially, **verifies** the generated tools run
in a sandbox, self-repairing on failure. It outputs an **MCP** server, ready for AI use.

**Q: Why intercept XHR/fetch instead of scraping HTML?**
A: The real contract is the JSON API behind the UI. Intercepting it gives precise methods,
paths, payloads, and status codes — far more reliable than parsing rendered HTML.

**Q: What exactly does "verified" mean here?**
A: The generated tools are executed against a **replay of the recorded responses** inside an
isolated sandbox; a bundle passes only when all tool calls succeed. If they don't, an LLM repairs
the code and we retry. It's deterministic, closed-loop verification.

**Q: Isn't running generated code dangerous?**
A: Yes — which is why it never runs on the host. It runs in a throwaway Docker container with
`--network none`, CPU/memory caps, and only an in-container replay to talk to. Dev convenience
modes (local/fake) are clearly labeled.

**Q: Where does the LLM come in, and is it required?**
A: Only for optional naming polish and **self-repair** on verification failure. The discovery →
spec → codegen → verify path is fully deterministic and runs with **no LLM** (and no keys).

**Q: How do you detect endpoint dependencies?**
A: For each endpoint that needs a path param, we look for other endpoints whose response
produces a field of that name (with an `_id`→`id` + resource-name heuristic), and record the
edge. It's deterministic and shown in the manifest.

**Q: How do you keep secrets out?**
A: Sensitive request headers are redacted at capture time, `.env` is gitignored, and the sandbox
has no network — so neither secrets nor untrusted code escape.

**Q: How is it tested without a browser or Docker?**
A: A sample `.har` provides deterministic input, codegen is deterministic, and a fake verifier
stands in for the sandbox — so the full pipeline runs offline in CI.

**Q: What's the hardest part / what would you do next?**
A: The browser + sandbox are ~70% of the effort and the only parts with real security/cost risk.
Next: auth/stateful journeys, value-flow dependency tracing, gVisor isolation, and a bundle
registry.
