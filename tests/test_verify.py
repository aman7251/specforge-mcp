"""Verification: plan building + the fake verifier + repair loop short-circuit."""
from __future__ import annotations

from specforge.codegen import generate_bundle
from specforge.config import Settings
from specforge.verify import FakeVerifier, build_plan, forge_verify


def test_build_plan_uses_examples(spec):
    plan = build_plan(spec)
    by_op = {c["op_id"]: c["kwargs"] for c in plan}
    assert by_op["get_api_users_by_user_id"]["user_id"] == "1"
    assert "body" in by_op["post_api_users"]


def test_fake_verifier_passes(spec, observations):
    bundle = generate_bundle(spec)
    result = FakeVerifier(passed=True).verify(bundle, spec, observations)
    assert result.passed
    assert result.passed_tools == result.total_tools == len(spec.endpoints)
    assert result.pass_rate == 1.0


def test_forge_verify_no_llm_no_repair(spec, observations):
    bundle = generate_bundle(spec)
    settings = Settings(verifier="fake", groq_api_key="")  # no LLM -> no repair loop
    out_bundle, result = forge_verify(spec, bundle, observations, settings=settings)
    assert result.passed
    assert out_bundle["client.py"] == bundle["client.py"]
