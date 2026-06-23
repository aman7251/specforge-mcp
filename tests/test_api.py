"""FastAPI smoke test (demo mode, no Redis)."""
from __future__ import annotations

import importlib


def _client(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DEMO_MODE", "1")
    from specforge import config

    config.get_settings.cache_clear()
    import specforge.api as api

    importlib.reload(api)
    return TestClient(api.app)


def test_health_ok(monkeypatch):
    with _client(monkeypatch) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert "verifier" in body
        assert body["queue"] is False


def test_unknown_job_404(monkeypatch):
    with _client(monkeypatch) as client:
        assert client.get("/jobs/nope").status_code == 404
