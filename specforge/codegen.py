"""Layer 3 — Synthesis (deterministic code generation).

From an `ApiSpec`, generate a self-contained MCP bundle:
  * client.py      — a typed httpx client (one method per endpoint)
  * mcp_server.py  — an MCP server (FastMCP) exposing each endpoint as a tool
  * manifest.json  — tools/resources/prompts manifest
  * requirements.txt, README.md

The generation is deterministic so the output is reproducible and verifiable. An LLM
is only used later (in `verify.py`) to repair the bundle if verification fails.
"""
from __future__ import annotations

import json
import re

from specforge.models import ApiSpec, EndpointSpec
from specforge.spec import py_type

_BODY_METHODS = {"POST", "PUT", "PATCH"}


def _ident(name: str) -> str:
    s = re.sub(r"[^0-9a-zA-Z_]", "_", name)
    if not s or s[0].isdigit():
        s = "_" + s
    return s


def _json_type(py: str) -> str:
    return {"int": "integer", "float": "number", "bool": "boolean", "str": "string"}.get(py, "string")


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "discovered-api"


def _method_signature(ep: EndpointSpec) -> tuple[list[str], list[tuple[str, str]], bool]:
    """Return (signature_parts, query_pairs[(qkey, var)], has_body)."""
    reserved: set[str] = set()
    sig: list[str] = []
    for p in ep.params:
        if p.location == "path":
            sig.append(f"{p.name}: {p.type}")
            reserved.add(p.name)
    has_body = ep.request_schema is not None and ep.method in _BODY_METHODS
    if has_body:
        sig.append("body: dict[str, Any] | None = None")
        reserved.add("body")
    query_pairs: list[tuple[str, str]] = []
    for p in ep.params:
        if p.location != "query":
            continue
        var = _ident(p.name)
        while var in reserved:
            var += "_q"
        reserved.add(var)
        sig.append(f"{var}: {p.type} | None = None")
        query_pairs.append((p.name, var))
    return sig, query_pairs, has_body


def _client_method(ep: EndpointSpec) -> str:
    sig, query_pairs, has_body = _method_signature(ep)
    sig_str = ", ".join(["self", *sig])
    lines = [f"    def {ep.operation_id}({sig_str}) -> Any:"]
    lines.append(f'        """{ep.summary}"""')
    lines.append(f'        path = f"{ep.path_template}"')
    if query_pairs:
        items = ", ".join(f'"{qkey}": {var}' for qkey, var in query_pairs)
        lines.append(f"        _params = {{{items}}}")
        lines.append("        _params = {k: v for k, v in _params.items() if v is not None}")
    else:
        lines.append("        _params = {}")
    call = f'        _resp = self._client.request("{ep.method}", path, params=_params'
    if has_body:
        call += ", json=body"
    call += ")"
    lines.append(call)
    lines.append("        _resp.raise_for_status()")
    lines.append("        try:")
    lines.append("            return _resp.json()")
    lines.append("        except Exception:")
    lines.append("            return _resp.text")
    return "\n".join(lines)


def generate_client(spec: ApiSpec) -> str:
    methods = "\n\n".join(_client_method(ep) for ep in spec.endpoints) or "    pass"
    return f'''"""Auto-generated typed API client (httpx). DO NOT EDIT BY HAND."""
from __future__ import annotations

from typing import Any

import httpx


class Client:
    """Typed client for: {spec.title}"""

    def __init__(self, base_url: str = "{spec.base_url}", timeout: float = 30.0, headers: dict[str, str] | None = None):
        self._client = httpx.Client(base_url=base_url, timeout=timeout, headers=headers or {{}})

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "Client":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

{methods}
'''


def _tool_fn(ep: EndpointSpec) -> str:
    sig, query_pairs, has_body = _method_signature(ep)
    sig_str = ", ".join(sig)
    args = [f"{p.name}={p.name}" for p in ep.params if p.location == "path"]
    if has_body:
        args.append("body=body")
    args += [f"{var}={var}" for _, var in query_pairs]
    args_str = ", ".join(args)
    return (
        f"@mcp.tool()\n"
        f"def {ep.operation_id}({sig_str}) -> Any:\n"
        f'    """{ep.summary}"""\n'
        f"    return _client.{ep.operation_id}({args_str})"
    )


def generate_mcp_server(spec: ApiSpec) -> str:
    tools = "\n\n\n".join(_tool_fn(ep) for ep in spec.endpoints) or "# no tools discovered"
    return f'''"""Auto-generated MCP server exposing the discovered API as tools."""
from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from client import Client

mcp = FastMCP("{_slug(spec.title)}")
_client = Client(base_url=os.environ.get("TARGET_BASE_URL", "{spec.base_url}"))


{tools}


if __name__ == "__main__":
    mcp.run()
'''


def generate_manifest(spec: ApiSpec) -> dict:
    tools = []
    for ep in spec.endpoints:
        properties: dict[str, dict] = {}
        required: list[str] = []
        for p in ep.params:
            properties[p.name] = {"type": _json_type(p.type)}
            if p.required:
                required.append(p.name)
        if ep.request_schema is not None and ep.method in _BODY_METHODS:
            properties["body"] = {"type": "object"}
        tools.append(
            {
                "name": ep.operation_id,
                "description": ep.summary,
                "method": ep.method,
                "path": ep.path_template,
                "depends_on": ep.depends_on,
                "inputSchema": {"type": "object", "properties": properties, "required": required},
            }
        )
    return {
        "name": _slug(spec.title),
        "version": "0.1.0",
        "description": f"MCP server generated from {spec.title}",
        "base_url": spec.base_url,
        "tools": tools,
        "resources": [],
        "prompts": [],
    }


def generate_bundle(spec: ApiSpec) -> dict[str, str]:
    """Return {filename: content} for the full MCP bundle."""
    manifest = generate_manifest(spec)
    readme = (
        f"# {spec.title} — MCP server\n\n"
        f"Auto-generated by SpecForge-MCP from {spec.base_url or 'recorded traffic'}.\n\n"
        f"- {len(spec.endpoints)} tools\n\n"
        "## Run\n```bash\npip install -r requirements.txt\npython mcp_server.py\n```\n"
    )
    return {
        "client.py": generate_client(spec),
        "mcp_server.py": generate_mcp_server(spec),
        "manifest.json": json.dumps(manifest, indent=2),
        "requirements.txt": "httpx>=0.27.0\nmcp>=1.2.0\n",
        "README.md": readme,
    }
