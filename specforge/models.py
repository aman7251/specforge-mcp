"""Pydantic schemas shared across the forge pipeline, API and UI."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ForgeStatus(str, Enum):
    queued = "queued"
    running = "running"
    done = "done"
    error = "error"


class EndpointObservation(BaseModel):
    """One captured XHR/fetch request+response seen during discovery."""

    method: str
    url: str
    path: str
    query: dict[str, str] = Field(default_factory=dict)
    request_headers: dict[str, str] = Field(default_factory=dict)
    request_body: Any = None
    status: int = 0
    response_body: Any = None
    content_type: str = ""


class ParamSpec(BaseModel):
    name: str
    location: str  # "path" | "query"
    type: str = "string"  # python type name
    required: bool = True
    example: Any = None


class EndpointSpec(BaseModel):
    operation_id: str
    method: str
    path_template: str  # e.g. /users/{id}
    summary: str = ""
    params: list[ParamSpec] = Field(default_factory=list)
    request_schema: dict | None = None  # json-schema-ish
    response_schema: dict | None = None
    sample_response: Any = None
    depends_on: list[str] = Field(default_factory=list)  # operation_ids this endpoint needs


class ApiSpec(BaseModel):
    title: str = "Discovered API"
    base_url: str = ""
    endpoints: list[EndpointSpec] = Field(default_factory=list)

    def endpoint_graph(self) -> dict[str, list[str]]:
        return {e.operation_id: e.depends_on for e in self.endpoints}


class VerificationResult(BaseModel):
    passed: bool = False
    iterations: int = 0
    total_tools: int = 0
    passed_tools: int = 0
    failures: list[str] = Field(default_factory=list)
    backend: str = ""
    log: list[str] = Field(default_factory=list)

    @property
    def pass_rate(self) -> float:
        if self.total_tools == 0:
            return 0.0
        return round(self.passed_tools / self.total_tools, 3)


class ForgeRequest(BaseModel):
    target: str = Field(min_length=1)  # URL to crawl, or path to a .har file
    title: str = "Discovered API"


class ForgeResult(BaseModel):
    job_id: str
    status: ForgeStatus = ForgeStatus.queued
    target: str = ""
    api_spec: ApiSpec | None = None
    files: dict[str, str] = Field(default_factory=dict)  # filename -> generated content
    verification: VerificationResult | None = None
    usage: dict = Field(default_factory=dict)
    log: list[str] = Field(default_factory=list)
    error: str = ""
    created_at: str = Field(default_factory=_now)
    updated_at: str = Field(default_factory=_now)

    @property
    def num_endpoints(self) -> int:
        return len(self.api_spec.endpoints) if self.api_spec else 0
