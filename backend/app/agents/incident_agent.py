"""Incident routing (PRD section 5, item 7). The route follows the RACI row for incident response and
the escalation clock follows the service tier of the affected domain.
"""

from __future__ import annotations

from typing import Any

from app.agents.service_tier_agent import tier_targets

ROUTES: dict[str, dict[str, Any]] = {
    "source_defect": {
        "accountable": "domain_owner", "responsible": "data_steward",
        "consulted": ["security"], "informed": ["evaluation_lead"],
        "why": "A wrong or stale source is owned by the source authority.",
    },
    "policy_defect": {
        "accountable": "security_lead", "responsible": "platform_owner",
        "consulted": ["domain_owner"], "informed": ["evaluation_lead"],
        "why": "An access rule that is wrong affects every domain that shares the policy service.",
    },
    "platform_incident": {
        "accountable": "platform_owner", "responsible": "platform_owner",
        "consulted": ["security_lead"], "informed": ["domain_owner"],
        "why": "Outages and failed services belong to the platform.",
    },
    "answer_quality_regression": {
        "accountable": "domain_owner", "responsible": "evaluation_lead",
        "consulted": ["data_steward"], "informed": ["platform_owner"],
        "why": "A groundedness or hit-rate drop is judged against the domain evaluation set.",
    },
}

ESCALATION = [
    "On-call owner (first response)",
    "Accountable owner (after one response window)",
    "Platform owner and security lead (after two response windows)",
]


def route_incident(kind: str, service_tier: str | None = None) -> dict[str, Any]:
    if kind not in ROUTES:
        raise KeyError(f"unknown incident kind: {kind}")
    tier = service_tier or "standard_production"
    window = tier_targets(tier)["incident_response_minutes"]
    return {
        **ROUTES[kind],
        "kind": kind,
        "response_window_minutes": window,
        "escalation": [f"{step} at {window * (i + 1)} minutes" for i, step in enumerate(ESCALATION)],
    }
