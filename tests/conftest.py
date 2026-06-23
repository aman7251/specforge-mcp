"""Shared fixtures. Everything runs offline from the sample HAR — no keys/Docker/network."""
from __future__ import annotations

from pathlib import Path

import pytest

from specforge.discovery import from_har
from specforge.spec import build_spec

SAMPLE_HAR = Path(__file__).resolve().parent.parent / "samples" / "sample.har"


@pytest.fixture
def observations():
    return from_har(SAMPLE_HAR)


@pytest.fixture
def spec(observations):
    return build_spec(observations, title="Demo Users API")
