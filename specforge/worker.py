"""arq worker: runs the (multi-minute) forge pipeline off the HTTP request path."""
from __future__ import annotations

from arq.connections import RedisSettings

from specforge.config import get_settings
from specforge.forge import run_forge
from specforge.models import ForgeStatus
from specforge.store import load, save


async def forge_job(ctx: dict, job_id: str, target: str, title: str) -> str:
    result = load(job_id)
    if result is None:
        return job_id
    result.status = ForgeStatus.running
    save(result)

    def emit(msg: str) -> None:
        current = load(job_id)
        if current is not None:
            current.log.append(msg)
            save(current)

    try:
        import anyio

        final = await anyio.to_thread.run_sync(
            lambda: run_forge(target, job_id=job_id, title=title, emit=emit)
        )
        save(final)
    except Exception as exc:  # noqa: BLE001
        result = load(job_id) or result
        result.status = ForgeStatus.error
        result.error = f"{type(exc).__name__}: {exc}"
        save(result)
    return job_id


class WorkerSettings:
    functions = [forge_job]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 2
    job_timeout = 900
