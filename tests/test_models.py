"""Model props + demo sample round-trip."""
from __future__ import annotations

from pathlib import Path

from specforge.models import ForgeResult, VerificationResult


def test_pass_rate():
    v = VerificationResult(total_tools=4, passed_tools=3)
    assert v.pass_rate == 0.75
    assert VerificationResult().pass_rate == 0.0


def test_demo_sample_round_trips():
    p = Path(__file__).resolve().parent.parent / "samples" / "demo_job.json"
    r = ForgeResult.model_validate_json(p.read_text(encoding="utf-8"))
    assert r.status.value == "done"
    assert r.num_endpoints == 4
    assert r.verification.passed
    assert "mcp_server.py" in r.files
