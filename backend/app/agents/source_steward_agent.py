"""Source registration (PRD section 5, item 3; section 7 SourceRegistration).

A source is registered by a data steward with a named authoritative owner, a classification, a refresh
SLO, a retention policy, a deletion contract and an access scope. A source may only grant access to its
own domain: an access scope naming another domain's reader role is refused (cross-domain negative test).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.agents.slo_agent import freshness_status

ROLE_WORDS = {"team", "office", "desk", "department", "group", "owner", "steward", "role"}


def validate_source(body: dict[str, Any], *, domain_id: str, today: date) -> list[str]:
    errors: list[str] = []
    owner = str(body.get("authoritative_owner", "")).strip()
    if len(owner.split()) < 2 or any(word in owner.lower().split() for word in ROLE_WORDS):
        errors.append("authoritative_owner must be a named person (first and last name), not a team or role")
    for scope in body.get("access_scope", []):
        if not scope.startswith("reader:") and scope != "clearance:restricted":
            errors.append(f"access_scope entry '{scope}' is not a reader or clearance role")
        elif scope.startswith("reader:") and scope != f"reader:{domain_id}":
            errors.append(f"access_scope grants another domain: {scope}")
    try:
        updated = date.fromisoformat(str(body.get("last_updated")))
        if updated > today:
            errors.append("last_updated cannot be in the future")
    except ValueError:
        errors.append("last_updated must be an ISO date (YYYY-MM-DD)")
    return errors


def with_freshness(source: dict[str, Any], today: date) -> dict[str, Any]:
    last = source["last_updated"]
    last = last if isinstance(last, date) else date.fromisoformat(str(last))
    return {**source, "freshness": freshness_status(last, int(source["refresh_slo_days"]), today)}
