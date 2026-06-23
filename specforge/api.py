"""FastAPI surface: enqueue forge jobs and serve their status/results."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, HTTPException

from specforge.config import get_settings
from specforge.models import ForgeRequest, ForgeResult
from specforge.store import create, load

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = None
    if not settings.demo_mode:
        try:
            app.state.redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        except Exception:  # noqa: BLE001
            app.state.redis = None
    yield
    if app.state.redis is not None:
        await app.state.redis.close()


app = FastAPI(title="SpecForge-MCP API", version="0.1.0", lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "demo_mode": settings.demo_mode,
        "verifier": settings.verifier,
        "provider": settings.llm_provider,
        "queue": app.state.redis is not None,
    }


@app.post("/forge", response_model=ForgeResult)
async def forge(req: ForgeRequest) -> ForgeResult:
    job_id = uuid.uuid4().hex[:12]
    result = create(job_id, req.target)
    if app.state.redis is None:
        raise HTTPException(status_code=503, detail="Job queue unavailable. Start Redis + the arq worker, or use DEMO_MODE.")
    await app.state.redis.enqueue_job("forge_job", job_id, req.target, req.title)
    return result


@app.get("/jobs/{job_id}", response_model=ForgeResult)
async def get_job(job_id: str) -> ForgeResult:
    result = load(job_id)
    if result is None:
        raise HTTPException(status_code=404, detail="job not found")
    return result
