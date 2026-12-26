"""Service tiers: development, standard production and critical production.

Each tier fixes the SLO targets and the support commitment that a domain product must meet.
Groundedness and freshness are SLOs as well as latency and availability (PRD section 9).
"""

from __future__ import annotations

from typing import Any

SERVICE_TIERS: dict[str, dict[str, Any]] = {
    "development": {
        "label": "Development",
        "availability_pct": 95.0,
        "p95_latency_ms": 3000,
        "groundedness_min": 0.70,
        "source_freshness_pct": 80.0,
        "support": "Business hours, next business day. No on-call.",
        "incident_response_minutes": 1440,
        "on_call": False,
    },
    "standard_production": {
        "label": "Standard production",
        "availability_pct": 99.0,
        "p95_latency_ms": 1500,
        "groundedness_min": 0.80,
        "source_freshness_pct": 90.0,
        "support": "12 x 5 support with business-hours on-call. Four-hour response.",
        "incident_response_minutes": 240,
        "on_call": True,
    },
    "critical_production": {
        "label": "Critical production",
        "availability_pct": 99.9,
        "p95_latency_ms": 800,
        "groundedness_min": 0.90,
        "source_freshness_pct": 95.0,
        "support": "24 x 7 on-call with a named on-call owner. Thirty-minute response.",
        "incident_response_minutes": 30,
        "on_call": True,
    },
}

CRITICAL_COHORT = 5000


def assign_tier(*, risk_tier: str, cohort_size: int, has_restricted_sources: bool = False,
                production_intent: bool = True) -> tuple[str, list[str]]:
    """Platform fit assessment. Returns the tier and the rationale that the onboarding record keeps."""
    rationale: list[str] = []
    if not production_intent:
        rationale.append("Not intended for production users: development tier.")
        return "development", rationale
    if risk_tier == "high":
        rationale.append("High risk tier: safety or customer-impacting answers need 24 x 7 cover.")
        return "critical_production", rationale
    if cohort_size >= CRITICAL_COHORT:
        rationale.append(f"Cohort of {cohort_size} users is at or above the {CRITICAL_COHORT} critical threshold.")
        return "critical_production", rationale
    rationale.append("Low risk tier and cohort below the critical threshold: standard production.")
    if has_restricted_sources:
        rationale.append("Restricted sources are present: security sign-off is required at release.")
    return "standard_production", rationale


def tier_targets(tier: str) -> dict[str, Any]:
    if tier not in SERVICE_TIERS:
        raise KeyError(f"unknown service tier: {tier}")
    return SERVICE_TIERS[tier]
