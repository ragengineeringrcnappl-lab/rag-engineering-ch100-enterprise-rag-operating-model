"""Control-plane client for the data plane's internal endpoints. Service-authenticated. Used for release
evidence, SLO reports, cost allocation and the retirement drill. Failures surface as DataPlaneError (502)."""

from __future__ import annotations

from typing import Any

import httpx


class DataPlaneError(Exception):
    pass


class DataPlaneClient:
    def __init__(self, base_url: str, service_secret: str, timeout_seconds: float = 10.0, transport=None):
        self._client = httpx.Client(base_url=base_url, timeout=timeout_seconds, transport=transport,
                                    headers={"X-Service-Identity": "control-plane", "X-Service-Key": service_secret})

    def _get(self, path: str) -> Any:
        try:
            response = self._client.get(path)
        except httpx.HTTPError as exc:
            raise DataPlaneError(f"data plane unreachable: {type(exc).__name__}") from exc
        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise DataPlaneError(f"data plane returned {response.status_code} for {path}")
        return response.json()

    def evaluation(self, run_id: str) -> dict[str, Any] | None:
        return self._get(f"/internal/evaluations/{run_id}")

    def query_log(self, domain_id: str) -> list[dict[str, Any]]:
        return self._get(f"/internal/domains/{domain_id}/query-log") or []

    def metrics(self) -> dict[str, Any]:
        return self._get("/internal/metrics/domains") or {}

    def export(self, domain_id: str) -> dict[str, Any]:
        return self._get(f"/internal/domains/{domain_id}/export") or {}

    def purge(self, domain_id: str) -> dict[str, Any]:
        try:
            response = self._client.post(f"/internal/domains/{domain_id}/purge")
        except httpx.HTTPError as exc:
            raise DataPlaneError(f"data plane unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 400:
            raise DataPlaneError(f"purge failed with {response.status_code}")
        return response.json()

    def close(self) -> None:
        self._client.close()
