"""JSON-file job store under jobs/. Simple and transparent for an MVP."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from specforge.models import ForgeResult, ForgeStatus

JOBS_DIR = Path(__file__).resolve().parent.parent / "jobs"
JOBS_DIR.mkdir(exist_ok=True)


def _path(job_id: str) -> Path:
    return JOBS_DIR / f"{job_id}.json"


def save(result: ForgeResult) -> None:
    result.updated_at = datetime.now(timezone.utc).isoformat()
    _path(result.job_id).write_text(result.model_dump_json(indent=2), encoding="utf-8")


def load(job_id: str) -> ForgeResult | None:
    p = _path(job_id)
    if not p.exists():
        return None
    return ForgeResult.model_validate_json(p.read_text(encoding="utf-8"))


def create(job_id: str, target: str) -> ForgeResult:
    result = ForgeResult(job_id=job_id, target=target, status=ForgeStatus.queued)
    save(result)
    return result
