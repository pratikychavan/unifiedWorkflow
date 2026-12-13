"""HTTP client for talking to the Causality web app from IDE / jobs."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from warpdrive.context import get_context


class CausalityClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        token: str | None = None,
        tenant: str | None = None,
        package_key: str | None = None,
    ) -> None:
        ctx = get_context()
        self.base_url = (base_url or ctx.api_url).rstrip("/")
        self.token = token if token is not None else ctx.token
        self.tenant = tenant if tenant is not None else ctx.tenant
        self.package_key = package_key if package_key is not None else ctx.package_key

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.tenant:
            headers["X-Causality-Tenant"] = self.tenant
            headers["X-Nimbus-Tenant"] = self.tenant  # legacy
        if self.package_key:
            headers["X-Causality-Package"] = self.package_key
            headers["X-Nimbus-Package"] = self.package_key  # legacy
        return headers

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        query: dict | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query:
            url = f"{url}?{urllib.parse.urlencode({k: v for k, v in query.items() if v})}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers=self._headers(), method=method
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            err = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(
                f"Causality API {method} {path} → {exc.code}: {err}"
            ) from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/api/warpdrive/health/") or {}

    def session_context(self) -> dict[str, Any]:
        return self._request("GET", "/api/warpdrive/context/") or {}

    def get_package(self, key: str | None = None) -> dict[str, Any]:
        key = key or self.package_key
        if not key:
            raise ValueError("package_key required")
        return self._request("GET", f"/api/warpdrive/packages/{key}/") or {}

    def get_inputs(self, package_key: str | None = None) -> dict[str, Any]:
        key = package_key or self.package_key
        return (
            self._request(
                "GET",
                "/api/warpdrive/inputs/",
                query={"package": key} if key else None,
            )
            or {}
        )

    def post_outputs(self, outputs: dict[str, Any]) -> dict[str, Any]:
        return (
            self._request(
                "POST",
                "/api/warpdrive/outputs/",
                {
                    "package_key": self.package_key,
                    "outputs": outputs,
                },
            )
            or {}
        )

    def get_data_asset(self, key: str) -> dict[str, Any]:
        return self._request("GET", f"/api/warpdrive/data-assets/{key}/") or {}

    def get_model_asset(self, key: str) -> dict[str, Any]:
        return self._request("GET", f"/api/warpdrive/model-assets/{key}/") or {}

    def list_data_assets(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/api/warpdrive/data-assets/") or {}
        return list(data.get("results") or data.get("items") or [])

    def list_model_assets(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/api/warpdrive/model-assets/") or {}
        return list(data.get("results") or data.get("items") or [])


# Back-compat alias
NimbusClient = CausalityClient


def from_env(**kwargs) -> CausalityClient:
    return CausalityClient(**kwargs)


client = from_env
