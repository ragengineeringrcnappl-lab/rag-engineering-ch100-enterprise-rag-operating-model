"""Identity node (data plane). Verifies the user's signed token and returns the subject's claims.

Production replaces the demo issuer with Microsoft Entra ID (OIDC). The claim names stay the same.
"""

from __future__ import annotations

from app.security.tokens import TokenError, verify_token


async def run(state: dict, deps) -> dict:
    try:
        claims = verify_token(state["token"], deps.settings.identity_secret)
    except TokenError as exc:
        return {"allowed": False, "reason_code": "UNAUTHENTICATED", "error": str(exc)}
    return {"allowed": True, "claims": claims}
