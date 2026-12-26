"""RACI for the operating model. The matrix is the PRD's initial proposal (section 6).

Approvals are the RACI rows that must be signed before a release or a retirement goes ahead.
Each approval is a role key that a token must carry, for example `domain_owner:store_ops`.
The matrix is an initial proposal: the PRD says the final assignment must be agreed by the organization.
"""

from __future__ import annotations

ROLES = ["platform", "domain_owner", "data_steward", "security", "evaluation_lead"]

RACI: dict[str, dict[str, str]] = {
    "shared_runtime_and_platform_services": {"platform": "A/R", "domain_owner": "C", "data_steward": "I", "security": "C", "evaluation_lead": "C"},
    "source_authority_and_freshness": {"platform": "C", "domain_owner": "A", "data_steward": "R", "security": "C", "evaluation_lead": "I"},
    "domain_evaluation_set": {"platform": "C", "domain_owner": "A", "data_steward": "C", "security": "I", "evaluation_lead": "R"},
    "access_policy": {"platform": "R", "domain_owner": "A", "data_steward": "C", "security": "A/C", "evaluation_lead": "I"},
    "product_release": {"platform": "R", "domain_owner": "A", "data_steward": "C", "security": "C", "evaluation_lead": "R"},
    "incident_response": {"platform": "R", "domain_owner": "A", "data_steward": "C", "security": "C", "evaluation_lead": "I"},
    "product_retirement": {"platform": "R", "domain_owner": "A", "data_steward": "R", "security": "C", "evaluation_lead": "I"},
}

# Role keys a token must carry to sign each approval.
ROLE_KEYS = {
    "platform": "platform_owner",
    "security": "security_lead",
    "evaluation_lead": "evaluation_lead",
    "finops": "finops",
}


def _domain_key(role: str, domain_id: str) -> str:
    return f"{role}:{domain_id}"


def required_release_approvers(*, domain_id: str, service_tier: str, has_restricted_sources: bool) -> list[str]:
    """Role keys that must approve a product release.

    Domain owner (A), platform owner (R) and evaluation lead (R) always sign. Security signs when
    the tier is critical or restricted sources are present (Access policy row, A/C). FinOps signs the
    cost review: a control the PRD asks for in section 5 item 8 that the RACI does not name.
    """
    approvers = [_domain_key("domain_owner", domain_id), ROLE_KEYS["platform"], ROLE_KEYS["evaluation_lead"]]
    if service_tier == "critical_production" or has_restricted_sources:
        approvers.append(ROLE_KEYS["security"])
    approvers.append(ROLE_KEYS["finops"])
    return approvers


def required_retirement_approvers(*, domain_id: str) -> list[str]:
    """Product retirement: domain owner (A), platform owner (R) and data steward (R)."""
    return [_domain_key("domain_owner", domain_id), ROLE_KEYS["platform"], _domain_key("data_steward", domain_id)]


def missing_approvals(required: list[str], roles: list[str]) -> list[str]:
    held = set(roles)
    return [role for role in required if role not in held]


def owner_of(activity: str) -> dict[str, str]:
    if activity not in RACI:
        raise KeyError(f"unknown RACI activity: {activity}")
    return RACI[activity]
