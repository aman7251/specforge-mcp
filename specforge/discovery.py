"""Layer 1 — Discovery.

Capture the real XHR/fetch traffic of a web app (not just its HTML). Two sources:

  * `from_har(path)`        — parse a browser-exported .har file (offline, deterministic).
  * `discover_live(url)`    — drive the site with Playwright and intercept network calls.

Both return a list of `EndpointObservation`. Sensitive headers are redacted so nothing
secret leaks into the generated artifacts.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, parse_qs

from specforge.config import Settings, get_settings
from specforge.models import EndpointObservation

logger = logging.getLogger("specforge.discovery")

_SENSITIVE = {"authorization", "cookie", "set-cookie", "x-api-key", "x-auth-token"}
_JSON_HINT = ("application/json", "+json")


def _split_url(url: str) -> tuple[str, dict[str, str]]:
    p = urlparse(url)
    query = {k: v[0] for k, v in parse_qs(p.query).items()}
    return p.path or "/", query


def _redact(headers: dict[str, str]) -> dict[str, str]:
    return {k: ("<redacted>" if k.lower() in _SENSITIVE else v) for k, v in headers.items()}


def _maybe_json(text: str | None, content_type: str) -> Any:
    if not text:
        return None
    if any(h in content_type.lower() for h in _JSON_HINT):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None
    # some servers omit the header; try anyway
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def _is_apiish(content_type: str, resource_type: str) -> bool:
    if resource_type in {"xhr", "fetch"}:
        return True
    return any(h in content_type.lower() for h in _JSON_HINT)


# --------------------------------------------------------------------------- #
# HAR import (offline, deterministic)
# --------------------------------------------------------------------------- #
def from_har_dict(data: dict) -> list[EndpointObservation]:
    obs: list[EndpointObservation] = []
    for entry in data.get("log", {}).get("entries", []):
        req = entry.get("request", {})
        resp = entry.get("response", {})
        resource_type = entry.get("_resourceType", "")
        content = resp.get("content", {})
        content_type = content.get("mimeType", "")
        if not _is_apiish(content_type, resource_type):
            continue

        url = req.get("url", "")
        path, query = _split_url(url)
        headers = {h.get("name", ""): h.get("value", "") for h in req.get("headers", [])}
        request_body = _maybe_json(req.get("postData", {}).get("text"), req.get("postData", {}).get("mimeType", ""))
        response_body = _maybe_json(content.get("text"), content_type)
        if response_body is None and request_body is None and resource_type not in {"xhr", "fetch"}:
            continue

        obs.append(
            EndpointObservation(
                method=req.get("method", "GET").upper(),
                url=url,
                path=path,
                query=query,
                request_headers=_redact(headers),
                request_body=request_body,
                status=int(resp.get("status", 0) or 0),
                response_body=response_body,
                content_type=content_type,
            )
        )
    return obs


def from_har(path: str | Path) -> list[EndpointObservation]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return from_har_dict(data)


# --------------------------------------------------------------------------- #
# Live discovery with Playwright (runs on a machine with browsers installed)
# --------------------------------------------------------------------------- #
def discover_live(url: str, settings: Settings | None = None) -> list[EndpointObservation]:
    """Open `url`, click a few internal links, and intercept all XHR/fetch calls.

    Requires: `pip install playwright` then `playwright install chromium`.
    """
    settings = settings or get_settings()
    from playwright.sync_api import sync_playwright

    captured: list[EndpointObservation] = []

    def on_response(response) -> None:  # noqa: ANN001
        try:
            request = response.request
            if request.resource_type not in {"xhr", "fetch"}:
                return
            ct = response.headers.get("content-type", "")
            body: Any = None
            if any(h in ct.lower() for h in _JSON_HINT):
                try:
                    body = response.json()
                except Exception:  # noqa: BLE001
                    body = None
            path, query = _split_url(request.url)
            req_body = None
            try:
                req_body = json.loads(request.post_data) if request.post_data else None
            except (json.JSONDecodeError, TypeError):
                req_body = None
            captured.append(
                EndpointObservation(
                    method=request.method.upper(),
                    url=request.url,
                    path=path,
                    query=query,
                    request_headers=_redact(dict(request.headers)),
                    request_body=req_body,
                    status=response.status,
                    response_body=body,
                    content_type=ct,
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("capture error: %s", exc)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.on("response", on_response)
        page.goto(url, timeout=settings.nav_timeout_ms, wait_until="networkidle")

        # shallow same-origin crawl to trigger more API calls
        origin = urlparse(url).netloc
        try:
            hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.href)")
        except Exception:  # noqa: BLE001
            hrefs = []
        visited = 0
        for href in hrefs:
            if visited >= settings.max_pages:
                break
            if urlparse(href).netloc != origin:
                continue
            try:
                page.goto(href, timeout=settings.nav_timeout_ms, wait_until="networkidle")
                visited += 1
            except Exception:  # noqa: BLE001
                continue
        browser.close()

    return captured
