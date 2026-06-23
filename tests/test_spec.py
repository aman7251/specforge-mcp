"""Spec: templating, type inference, merging, dependency graph."""
from __future__ import annotations

from specforge.spec import infer_schema, operation_id, py_type, templatize


def test_templatize_numeric_id():
    tmpl, params = templatize("/api/users/1/posts/10")
    assert tmpl == "/api/users/{user_id}/posts/{post_id}"
    assert [p[0] for p in params] == ["user_id", "post_id"]


def test_operation_id():
    assert operation_id("GET", "/api/users/{user_id}") == "get_api_users_by_user_id"


def test_infer_and_py_type():
    schema = infer_schema({"id": 1, "name": "Ada", "tags": ["a"], "active": True})
    assert schema["type"] == "object"
    assert py_type(schema["properties"]["id"]) == "int"
    assert py_type(schema["properties"]["name"]) == "str"
    assert py_type(schema["properties"]["tags"]) == "list[str]"
    assert py_type(schema["properties"]["active"]) == "bool"


def test_build_spec_endpoints(spec):
    ops = {e.operation_id for e in spec.endpoints}
    assert ops == {
        "get_api_users",
        "get_api_users_by_user_id",
        "get_api_users_by_user_id_posts",
        "post_api_users",
    }
    assert spec.base_url == "https://demo.example"


def test_dependency_graph(spec):
    detail = next(e for e in spec.endpoints if e.operation_id == "get_api_users_by_user_id")
    # detail needs user_id, which the listing endpoint produces
    assert "get_api_users" in detail.depends_on


def test_post_has_request_schema(spec):
    post = next(e for e in spec.endpoints if e.operation_id == "post_api_users")
    assert post.request_schema is not None
    assert post.request_schema["properties"]["name"]["type"] == "string"
