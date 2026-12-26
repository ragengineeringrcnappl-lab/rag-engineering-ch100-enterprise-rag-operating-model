"""Data-plane enforcement. The data plane does not trust a decision because it arrived; it checks the
decision against this request before any retrieval.

Checks, in order:
  1. integrity and expiry of the signed envelope (forged, tampered or expired -> reject);
  2. subject binding (a decision issued to another person is a replay -> reject);
  3. domain binding (a decision for store_ops used on hr -> CROSS_DOMAIN_DENIED);
  4. the decision allows the request and the requested classification;
  5. model/index drift: the decision's embedding model must equal the model this service embeds with.
"""

from __future__ import annotations

import time

from app.models import PolicyDecision, SignedDecision
from app.security.envelope import EnvelopeError, verify_envelope


class EnforcementError(Exception):
    def __init__(self, reason_code: str, message: str):
        super().__init__(message)
        self.reason_code = reason_code


def enforce(
    envelope: SignedDecision,
    *,
    signing_key: str,
    subject_id: str,
    domain_id: str,
    classification: str,
    serving_model: str,
    now: float,
) -> PolicyDecision:
    try:
        decision = verify_envelope(envelope, signing_key, now)
    except EnvelopeError as exc:
        reason = "DECISION_EXPIRED" if "expired" in str(exc) else "ENVELOPE_INVALID"
        raise EnforcementError(reason, str(exc)) from exc

    if decision.subject_id != subject_id:
        raise EnforcementError("REPLAYED_DECISION", "decision was issued to a different subject")
    if decision.domain_id != domain_id:
        raise EnforcementError("CROSS_DOMAIN_DENIED", "decision was issued for a different domain")
    if not decision.allow:
        raise EnforcementError(decision.reason_code, f"decision denied: {decision.reason_code}")
    if classification not in decision.allowed_classifications:
        raise EnforcementError("CLASSIFICATION_NOT_PERMITTED", "classification not permitted by decision")
    if decision.embedding_model != serving_model:
        raise EnforcementError(
            "MODEL_INDEX_DRIFT",
            f"domain index was built with {decision.embedding_model}; this service embeds with {serving_model}",
        )
    return decision


async def run(state: dict, deps) -> dict:
    """Data-plane node: verify the envelope and bindings before retrieval. Failures set allowed=False."""
    try:
        decision = enforce(
            state["decision"],
            signing_key=deps.settings.decision_signing_key,
            subject_id=state["claims"]["sub"],
            domain_id=state["domain_id"],
            classification=state["classification"],
            serving_model=deps.settings.embedding_model_id,
            now=time.time(),
        )
    except EnforcementError as exc:
        return {"allowed": False, "reason_code": exc.reason_code, "error": str(exc)}
    return {"allowed": True, "reason_code": "ALLOWED", "decision": state["decision"], "policy_version": decision.policy_version}
