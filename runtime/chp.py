"""Client for JupyterHub-style configurable-http-proxy (host routing)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from django.conf import settings

logger = logging.getLogger(__name__)


def _api_base() -> str:
    return getattr(settings, "CHP_API_URL", "http://ide-proxy:8001").rstrip("/")


def _auth_header() -> dict[str, str]:
    token = getattr(settings, "CHP_API_TOKEN", "causality-chp-token")
    return {"Authorization": f"token {token}", "Content-Type": "application/json"}


def _request(method: str, path: str, body: dict | None = None) -> dict | list | None:
    url = f"{_api_base()}{path}"
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers=_auth_header(), method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        err = exc.read().decode("utf-8", errors="replace")
        logger.warning("CHP %s %s failed: %s %s", method, path, exc.code, err)
        raise RuntimeError(f"CHP API error {exc.code}: {err}") from exc


def add_host_route(hostname: str, target: str) -> None:
    """Register a host-routing entry (requires CHP --host-routing)."""
    hostname = hostname.strip().lower().rstrip(".")
    _request(
        "POST",
        f"/api/routes/{hostname}",
        {"target": target, "ws": True},
    )
    logger.info("CHP added host route %s → %s", hostname, target)


def delete_host_route(hostname: str) -> None:
    hostname = hostname.strip().lower().rstrip(".")
    try:
        _request("DELETE", f"/api/routes/{hostname}")
        logger.info("CHP deleted host route %s", hostname)
    except Exception as exc:  # noqa: BLE001
        logger.info("CHP delete host route %s: %s", hostname, exc)


def list_routes() -> dict:
    return _request("GET", "/api/routes") or {}
