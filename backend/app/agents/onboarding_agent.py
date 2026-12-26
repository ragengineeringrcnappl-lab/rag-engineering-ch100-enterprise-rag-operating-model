"""Onboarding plan (PRD section 8, lifecycle workflow). Reports where a domain is in the eight-stage
lifecycle, what is still missing, and the lead time from proposal to production.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.agents.lifecycle_agent import onboarding_stages

LINEAR = ["proposal", "discovery", "onboarding", "pilot", "production"]


def _done_stages(state: str) -> set[str]:
    if state == "retired":
        return set(LINEAR) | {"change", "suspended", "retired"}
    if state in ("change", "suspended"):
        return set(LINEAR)
    return set(LINEAR[: LINEAR.index(state) + 1])


def onboarding_plan(*, domain: dict[str, Any], sources: list[dict[str, Any]], releases: list[dict[str, Any]],
                    now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    state = domain["lifecycle_state"]
    done = _done_stages(state)
    stages = []
    for stage in onboarding_stages():
        key = stage["key"]
        status = "done" if key in done else "todo"
        if key == state:
            status = "active"
        stages.append({**stage, "status": status})

    created = domain["created_at"]
    launched = domain.get("launched_at")
    end = launched or now
    lead_days = round((end - created).total_seconds() / 86400, 2)
    owned = sum(1 for s in sources if s.get("authoritative_owner"))
    coverage = round(100.0 * owned / len(sources), 1) if sources else 0.0
    return {
        "domain_id": domain["domain_id"],
        "lifecycle_state": state,
        "service_tier": domain["service_tier"],
        "stages": stages,
        "lead_time_days": lead_days,
        "lead_time_basis": "proposal to production" if launched else "proposal to now (not yet launched)",
        "releases": len(releases),
        "source_accountability_pct": coverage,
        "sources": len(sources),
    }
