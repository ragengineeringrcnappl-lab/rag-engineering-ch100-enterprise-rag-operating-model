"""Policy decision agent.

Control-plane side: `evaluate_access` decides whether a subject may query a domain at a classification,
and the decision is signed by the control plane (see app/security/envelope.py).
Data-plane side: `run` asks the control plane for that decision for the current request.

Order of checks (the first failing check sets reason_code):
  1. entitlement: the token carries reader:<domain>. A token that holds reader roles for other
     domains only is CROSS_DOMAIN_DENIED; a token with no reader role is NOT_ENTITLED.
  2. lifecycle: retired, suspended or not-yet-live domains are refused.
  3. grant: the subject has an active grant in control.grants (revocation takes effect here).
  4. classification: restricted content needs clearance:restricted.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.agents.lifecycle_agent import serves_queries
from app.models import DecisionRequest, PolicyDecision

POLICY_VERSION = "policy-100-2026.12"
CLASS_ORDER = ["public", "internal", "restricted"]


def allowed_classes(requested: str, roles: list[str]) -> list[str]:
    ceiling = CLASS_ORDER.index(requested)
    cleared = "clearance:restricted" in roles
    return [c for c in CLASS_ORDER[: ceiling + 1] if c != "restricted" or cleared]


def evaluate_access(
    *,
    domain: dict[str, Any] | None,
    subject: dict[str, Any],
    request: DecisionRequest,
    grant_active: bool,
    now: float,
    decision_ttl_seconds: int,
    high_risk_ttl_seconds: int,
) -> PolicyDecision:
    roles = list(subject.get("roles", []))
    domain_id = request.domain_id
    decision_id = uuid.uuid4().hex

    def deny(reason: str, risk: str = "low") -> PolicyDecision:
        return PolicyDecision(
            decision_id=decision_id, subject_id=subject["sub"], domain_id=domain_id, allow=False,
            reason_code=reason, policy_version=POLICY_VERSION, risk_tier=risk, allowed_classifications=[],
            embedding_model=(domain or {}).get("embedding_model", "none"),
            corpus_version=(domain or {}).get("corpus_version", "none"),
            index_version=(domain or {}).get("index_version", "none"),
            max_input_tokens=0, max_output_tokens=0, max_cost=0.0,
            issued_at=now, expires_at=now + decision_ttl_seconds,
        )

    if domain is None:
        return deny("DOMAIN_NOT_FOUND")
    risk = domain["risk_tier"]
    if f"reader:{domain_id}" not in roles:
        others = [r for r in roles if r.startswith("reader:")]
        return deny("CROSS_DOMAIN_DENIED" if others else "NOT_ENTITLED", risk)
    if domain["lifecycle_state"] == "retired":
        return deny("DOMAIN_RETIRED", risk)
    if domain["lifecycle_state"] == "suspended":
        return deny("DOMAIN_SUSPENDED", risk)
    if not serves_queries(domain["lifecycle_state"]):
        return deny("DOMAIN_NOT_LIVE", risk)
    if not grant_active:
        return deny("GRANT_REVOKED", risk)
    if request.classification == "restricted" and "clearance:restricted" not in roles:
        return deny("CLASSIFICATION_NOT_PERMITTED", risk)

    high = risk == "high"
    ttl = high_risk_ttl_seconds if high else decision_ttl_seconds
    return PolicyDecision(
        decision_id=decision_id, subject_id=subject["sub"], domain_id=domain_id, allow=True,
        reason_code="ALLOWED", policy_version=POLICY_VERSION, risk_tier=risk,
        allowed_classifications=allowed_classes(request.classification, roles),  # type: ignore[arg-type]
        embedding_model=domain["embedding_model"], corpus_version=domain["corpus_version"],
        index_version=domain["index_version"],
        max_input_tokens=800 if high else 1200, max_output_tokens=200, max_cost=0.01,
        issued_at=now, expires_at=now + ttl,
    )


async def run(state: dict, deps) -> dict:
    """Data-plane node: request a signed decision from the control plane for this subject and domain."""
    try:
        envelope = await deps.control_plane.decide(
            user_token=state["token"],
            request_id=state["request_id"],
            domain_id=state["domain_id"],
            classification=state["classification"],
            embedding_model=deps.settings.embedding_model_id,
        )
    except Exception as exc:  # noqa: BLE001 - any failure fails closed
        return {"allowed": False, "reason_code": "CONTROL_PLANE_UNAVAILABLE", "error": type(exc).__name__}
    # A denial is still a signed decision: enforcement verifies it and sets the reason.
    return {"allowed": True, "decision": envelope, "policy_version": envelope.decision.policy_version}
