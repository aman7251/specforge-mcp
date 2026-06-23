"""Layer 2 — Context / analysis.

Turn raw observations into a structured `ApiSpec`:
  * templatize dynamic path segments ( /users/123 -> /users/{user_id} )
  * infer request/response field types from sample JSON
  * merge duplicate calls into one endpoint per (method, path template)
  * build a dependency graph (endpoint B needs an id produced by endpoint A)

All deterministic — no LLM required.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any
from urllib.parse import urlparse

from specforge.models import ApiSpec, EndpointObservation, EndpointSpec, ParamSpec

_ID_RE = re.compile(r"^(\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}|[0-9a-fA-F]{16,})$")


# ----------------------------- type inference ----------------------------- #
def infer_schema(value: Any) -> dict:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    if isinstance(value, list):
        return {"type": "array", "items": infer_schema(value[0]) if value else {"type": "object"}}
    if isinstance(value, dict):
        return {"type": "object", "properties": {k: infer_schema(v) for k, v in value.items()}}
    return {"type": "string"}


def py_type(schema: dict | None) -> str:
    if not schema:
        return "Any"
    t = schema.get("type")
    if t == "string":
        return "str"
    if t == "integer":
        return "int"
    if t == "number":
        return "float"
    if t == "boolean":
        return "bool"
    if t == "array":
        return f"list[{py_type(schema.get('items'))}]"
    if t == "object":
        return "dict[str, Any]"
    return "Any"


def _field_names(schema: dict | None) -> set[str]:
    names: set[str] = set()
    if not schema:
        return names
    if schema.get("type") == "object":
        for k, v in schema.get("properties", {}).items():
            names.add(k)
            names |= _field_names(v)
    elif schema.get("type") == "array":
        names |= _field_names(schema.get("items"))
    return names


# ----------------------------- path templating ---------------------------- #
def _singular(word: str) -> str:
    w = re.sub(r"[^a-zA-Z0-9]+", "", word)
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def templatize(path: str) -> tuple[str, list[tuple[str, str]]]:
    segs = path.split("/")
    out: list[str] = []
    params: list[tuple[str, str]] = []
    used: set[str] = set()
    for i, s in enumerate(segs):
        if s and _ID_RE.match(s):
            base = segs[i - 1] if i > 0 and segs[i - 1] else "item"
            name = f"{_singular(base)}_id" or "id"
            uniq, j = name, 2
            while uniq in used:
                uniq = f"{name}_{j}"
                j += 1
            used.add(uniq)
            out.append("{" + uniq + "}")
            params.append((uniq, s))
        else:
            out.append(s)
    return "/".join(out), params


def operation_id(method: str, template: str) -> str:
    parts = [method.lower()]
    for s in template.split("/"):
        if not s:
            continue
        if s.startswith("{"):
            parts.append("by_" + s[1:-1])
        else:
            parts.append(re.sub(r"[^a-zA-Z0-9]+", "_", s).strip("_").lower())
    return "_".join(p for p in parts if p) or f"{method.lower()}_root"


# ----------------------------- spec building ------------------------------- #
def _base_url(observations: list[EndpointObservation]) -> str:
    origins = []
    for o in observations:
        p = urlparse(o.url)
        if p.scheme and p.netloc:
            origins.append(f"{p.scheme}://{p.netloc}")
    return Counter(origins).most_common(1)[0][0] if origins else ""


def build_spec(observations: list[EndpointObservation], title: str = "Discovered API") -> ApiSpec:
    grouped: dict[tuple[str, str], list[tuple[EndpointObservation, list[tuple[str, str]]]]] = {}
    for o in observations:
        template, path_params = templatize(o.path)
        grouped.setdefault((o.method, template), []).append((o, path_params))

    endpoints: list[EndpointSpec] = []
    for (method, template), items in grouped.items():
        rep, path_params = items[0]
        # representative response/request samples (first non-empty)
        sample_response = next((o.response_body for o, _ in items if o.response_body is not None), None)
        sample_request = next((o.request_body for o, _ in items if o.request_body is not None), None)

        params: list[ParamSpec] = []
        for name, value in path_params:
            ptype = "int" if value.isdigit() else "str"
            params.append(ParamSpec(name=name, location="path", type=ptype, required=True, example=value))
        seen_q: set[str] = set()
        for o, _ in items:
            for qname, qval in o.query.items():
                if qname in seen_q:
                    continue
                seen_q.add(qname)
                params.append(
                    ParamSpec(
                        name=qname,
                        location="query",
                        type="int" if str(qval).isdigit() else "str",
                        required=False,
                        example=qval,
                    )
                )

        endpoints.append(
            EndpointSpec(
                operation_id=operation_id(method, template),
                method=method,
                path_template=template,
                summary=f"{method} {template}",
                params=params,
                request_schema=infer_schema(sample_request) if sample_request is not None else None,
                response_schema=infer_schema(sample_response) if sample_response is not None else None,
                sample_response=sample_response,
            )
        )

    _attach_dependencies(endpoints)
    return ApiSpec(title=title, base_url=_base_url(observations), endpoints=endpoints)


def _attach_dependencies(endpoints: list[EndpointSpec]) -> None:
    """Endpoint B depends on A if B needs a path param that A's response produces."""
    producers: list[tuple[EndpointSpec, set[str]]] = [(e, _field_names(e.response_schema)) for e in endpoints]
    for consumer in endpoints:
        needed = [p.name for p in consumer.params if p.location == "path"]
        deps: set[str] = set()
        for pname in needed:
            base = pname[:-3] if pname.endswith("_id") else pname
            for producer, fields in producers:
                if producer.operation_id == consumer.operation_id:
                    continue
                produces = pname in fields or ("id" in fields and base and base in producer.path_template)
                if produces:
                    deps.add(producer.operation_id)
        consumer.depends_on = sorted(deps)
