"""HTTP client the data plane uses to talk to the control plane.

* decide()    asks for a signed decision. It forwards the user's token and presents the service credential.
              Both are needed: the control plane derives the subject from the user token, never the service.
* login()     demo identities, used by the evaluation harness so that evaluation runs take the real path.
* sources()   the authoritative source registry for a domain (internal, service-authenticated).
"""

from __future__ import annotations

import httpx

from app.models import SignedDecision


class ControlPlaneUnavailable(Exception):
    """Network failure, timeout or 5xx. The request fails closed."""


class ControlPlaneClient:
    def __init__(self, base_url: str, service_secret: str, timeout_seconds: float, transport=None):
        self._service_secret = service_secret
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_seconds, transport=transport)

    def _service_headers(self) -> dict[str, str]:
        return {"X-Service-Identity": "data-plane", "X-Service-Key": self._service_secret}

    async def decide(self, *, user_token: str, request_id: str, domain_id: str, classification: str,
                     embedding_model: str) -> SignedDecision:
        try:
            response = await self._client.post(
                "/v1/decisions",
                json={"request_id": request_id, "domain_id": domain_id, "classification": classification,
                      "embedding_model": embedding_model},
                headers={"Authorization": f"Bearer {user_token}", **self._service_headers()},
            )
        except httpx.HTTPError as exc:
            raise ControlPlaneUnavailable(type(exc).__name__) from exc
        if response.status_code >= 500 or response.status_code == 401:
            # Denials are not errors: they come back as a signed decision with allow=false.
            # A 401 or 5xx means the decision could not be made, so the request fails closed.
            raise ControlPlaneUnavailable(f"control plane returned {response.status_code}")
        response.raise_for_status()
        return SignedDecision.model_validate(response.json())

    async def login(self, user_id: str) -> str:
        response = await self._client.post("/v1/auth/login", json={"user_id": user_id})
        response.raise_for_status()
        return response.json()["access_token"]

    async def sources(self, domain_id: str) -> list[dict]:
        try:
            response = await self._client.get(f"/internal/domains/{domain_id}/sources", headers=self._service_headers())
        except httpx.HTTPError as exc:
            raise ControlPlaneUnavailable(type(exc).__name__) from exc
        response.raise_for_status()
        return response.json()

    async def health(self) -> bool:
        try:
            response = await self._client.get("/health")
            return response.status_code == 200
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self._client.aclose()
