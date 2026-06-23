"""End-to-end forge run, fully offline (HAR import + deterministic codegen + fake verify)."""
from __future__ import annotations

from pathlib import Path

from specforge.config import Settings
from specforge.forge import run_forge

SAMPLE = str(Path(__file__).resolve().parent.parent / "samples" / "sample.har")


def test_forge_end_to_end():
    settings = Settings(verifier="fake", groq_api_key="", artifacts_dir="artifacts")
    result = run_forge(SAMPLE, job_id="t-e2e", title="Demo Users API", settings=settings)

    assert result.status.value == "done"
    assert result.num_endpoints == 4
    assert result.verification is not None and result.verification.passed
    assert "client.py" in result.files and "mcp_server.py" in result.files

    # the activity log names each stage
    joined = "\n".join(result.log)
    for stage in ("Discovery", "Analyze", "Synthesize", "Verify"):
        assert stage in joined


def test_forge_log_reports_dependencies():
    settings = Settings(verifier="fake", groq_api_key="")
    result = run_forge(SAMPLE, job_id="t-deps", title="Demo", settings=settings)
    spec = result.api_spec
    posts = next(e for e in spec.endpoints if e.operation_id == "get_api_users_by_user_id_posts")
    assert posts.depends_on  # posts depends on a user-producing endpoint
