"""A replay mock server built from recorded observations.

It serves each recorded response back at its method+path, with a template fallback
(so calling /users/{any-id} returns the recorded /users/{id} shape). This gives the
verifier a deterministic, offline target to call the generated client against —
no live access to the real app is needed to prove the generated tools work.
"""
from __future__ import annotations

import socket
import threading
import time
from contextlib import contextmanager
from typing import Iterator

from specforge.models import EndpointObservation
from specforge.spec import templatize


def build_replay_app(observations: list[EndpointObservation]):
    from fastapi import FastAPI, Request
    from fastapi.responses import JSONResponse

    exact: dict[tuple[str, str], tuple[int, object]] = {}
    templated: dict[tuple[str, str], tuple[int, object]] = {}
    for o in observations:
        exact[(o.method, o.path)] = (o.status or 200, o.response_body)
        t, _ = templatize(o.path)
        templated.setdefault((o.method, t), (o.status or 200, o.response_body))

    app = FastAPI()

    @app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def catch_all(full_path: str, request: Request):  # noqa: ANN201
        method = request.method
        path = "/" + full_path
        if (method, path) in exact:
            status, body = exact[(method, path)]
        else:
            t, _ = templatize(path)
            status, body = templated.get((method, t), (404, {"error": "not recorded"}))
        return JSONResponse(status_code=status or 200, content=body)

    return app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def serve_replay(observations: list[EndpointObservation]) -> Iterator[str]:
    """Run the replay app in a background thread; yield its base URL."""
    import uvicorn

    port = _free_port()
    app = build_replay_app(observations)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(50):
            if server.started:
                break
            time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
