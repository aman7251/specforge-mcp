"""Discovery: HAR parsing + header redaction."""
from __future__ import annotations

from specforge.discovery import from_har_dict


def test_har_import_count(observations):
    assert len(observations) == 4
    methods = {o.method for o in observations}
    assert {"GET", "POST"} <= methods


def test_paths_and_query(observations):
    paths = {o.path for o in observations}
    assert "/api/users" in paths
    assert "/api/users/1" in paths
    listing = next(o for o in observations if o.path == "/api/users")
    assert listing.query.get("page") == "1"


def test_sensitive_headers_redacted():
    data = {
        "log": {
            "entries": [
                {
                    "_resourceType": "xhr",
                    "request": {
                        "method": "GET",
                        "url": "https://x.example/api/secret",
                        "headers": [
                            {"name": "Authorization", "value": "Bearer SECRET"},
                            {"name": "Accept", "value": "application/json"},
                        ],
                    },
                    "response": {"status": 200, "content": {"mimeType": "application/json", "text": "{}"}},
                }
            ]
        }
    }
    obs = from_har_dict(data)
    assert obs[0].request_headers["Authorization"] == "<redacted>"
    assert obs[0].request_headers["Accept"] == "application/json"
