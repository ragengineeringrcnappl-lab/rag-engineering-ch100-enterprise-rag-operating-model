"""Product lifecycle (PRD section 5, item 9): proposal, discovery, onboarding, pilot, production,
change, suspension and retirement. Transitions are explicit; anything else is refused with 409.

Three kinds of transition exist:
  manual     a platform owner or domain owner moves the product forward (for example onboarding -> pilot)
  release    only an approved release moves a product into production
  retirement only the retirement workflow ends a product
"""

from __future__ import annotations

LIFECYCLE_STATES = [
    "proposal", "discovery", "onboarding", "pilot", "production", "change", "suspended", "retired",
]

MANUAL = {
    ("proposal", "discovery"),
    ("discovery", "onboarding"),
    ("onboarding", "pilot"),
    ("production", "suspended"),
    ("pilot", "suspended"),
}
RELEASE = {("pilot", "production"), ("change", "production"), ("suspended", "production")}
MODEL_CHANGE = {("production", "change"), ("pilot", "change")}
RETIREMENT_FROM = {"pilot", "production", "change", "suspended"}
SERVING = {"pilot", "production", "change"}


def can_transition(current: str, target: str, actor: str) -> bool:
    if current == "retired":
        return False
    if actor == "manual":
        return (current, target) in MANUAL
    if actor == "release":
        return (current, target) in RELEASE
    if actor == "model_change":
        return (current, target) in MODEL_CHANGE
    if actor == "retirement":
        return target == "retired" and current in RETIREMENT_FROM
    return False


def serves_queries(state: str) -> bool:
    return state in SERVING


def transition_error(current: str, target: str, actor: str) -> str | None:
    if can_transition(current, target, actor):
        return None
    if current == "retired":
        return "a retired domain cannot change state"
    if actor == "manual" and (current, target) in RELEASE:
        return "production is reached only through an approved release"
    return f"transition {current} -> {target} is not allowed for {actor}"


def manual_precondition_errors(current: str, target: str, *, active_sources: int, documents: int) -> list[str]:
    """Checks that must hold before a manual transition."""
    errors: list[str] = []
    if (current, target) == ("onboarding", "pilot"):
        if active_sources < 1:
            errors.append("register at least one source before entering pilot")
        if documents < 1:
            errors.append("ingest at least one document before entering pilot")
    return errors


def onboarding_stages() -> list[dict[str, str]]:
    return [
        {"key": "proposal", "label": "Proposal", "owner": "Domain business owner", "gate": "Business case and cohort"},
        {"key": "discovery", "label": "Discovery", "owner": "Platform owner", "gate": "Fit assessment and service tier"},
        {"key": "onboarding", "label": "Onboarding", "owner": "Data steward", "gate": "Sources registered with owners"},
        {"key": "pilot", "label": "Pilot", "owner": "Domain product team", "gate": "Ingestion verified"},
        {"key": "production", "label": "Production", "owner": "Release approvers", "gate": "Seven release gates pass"},
        {"key": "change", "label": "Change", "owner": "Domain owner", "gate": "Model or index change review"},
        {"key": "suspended", "label": "Suspension", "owner": "Domain owner or security lead", "gate": "Incident or policy defect"},
        {"key": "retired", "label": "Retirement", "owner": "Platform owner", "gate": "Export, revoke, delete, evidence"},
    ]
