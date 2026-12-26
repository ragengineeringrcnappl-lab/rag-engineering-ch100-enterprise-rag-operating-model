"""Shared builders for unit tests. No database or network access is needed."""

from __future__ import annotations

from app.models import DecisionRequest, PolicyDecision

NOW = 1_900_000_000.0
KEY = "unit-test-signing-key-0123456789abcdef"

DOMAIN_STORE = {
    "domain_id": "store_ops", "risk_tier": "high", "lifecycle_state": "production",
    "embedding_model": "local-hash-1536", "corpus_version": "corpus-a", "index_version": "idx-a",
}


def subject(*roles: str, sub: str = "store-lee") -> dict:
    return {"sub": sub, "name": sub, "roles": list(roles)}


def request(domain_id: str = "store_ops", classification: str = "public") -> DecisionRequest:
    return DecisionRequest(request_id="req-1", domain_id=domain_id, classification=classification)


def decision(**overrides) -> PolicyDecision:
    base = {
        "decision_id": "d-1", "subject_id": "store-lee", "domain_id": "store_ops", "allow": True,
        "reason_code": "ALLOWED", "policy_version": "policy-100-2026.12", "risk_tier": "low",
        "allowed_classifications": ["public", "internal"], "embedding_model": "local-hash-1536",
        "corpus_version": "corpus-a", "index_version": "idx-a", "max_input_tokens": 1200,
        "max_output_tokens": 200, "max_cost": 0.01, "issued_at": NOW, "expires_at": NOW + 300,
    }
    base.update(overrides)
    return PolicyDecision(**base)
