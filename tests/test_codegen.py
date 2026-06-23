"""Codegen: the generated bundle must be valid, parseable Python + JSON."""
from __future__ import annotations

import json

from specforge.codegen import generate_bundle


def test_bundle_files(spec):
    bundle = generate_bundle(spec)
    assert set(bundle) >= {"client.py", "mcp_server.py", "manifest.json", "requirements.txt", "README.md"}


def test_generated_client_compiles(spec):
    bundle = generate_bundle(spec)
    compile(bundle["client.py"], "client.py", "exec")  # raises on syntax error
    assert "def get_api_users(" in bundle["client.py"]
    assert "def post_api_users(self, body: dict[str, Any] | None = None)" in bundle["client.py"]


def test_generated_server_compiles(spec):
    bundle = generate_bundle(spec)
    compile(bundle["mcp_server.py"], "mcp_server.py", "exec")
    assert "@mcp.tool()" in bundle["mcp_server.py"]
    assert "from client import Client" in bundle["mcp_server.py"]


def test_manifest_tools(spec):
    bundle = generate_bundle(spec)
    manifest = json.loads(bundle["manifest.json"])
    names = {t["name"] for t in manifest["tools"]}
    assert "get_api_users_by_user_id" in names
    detail = next(t for t in manifest["tools"] if t["name"] == "get_api_users_by_user_id")
    assert "user_id" in detail["inputSchema"]["required"]
