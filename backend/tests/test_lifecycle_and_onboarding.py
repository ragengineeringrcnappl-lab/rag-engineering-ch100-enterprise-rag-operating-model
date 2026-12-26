"""Product lifecycle (PRD section 5, item 9; section 8 workflow)."""

from datetime import datetime, timedelta, timezone

from app.agents.lifecycle_agent import (
    can_transition,
    manual_precondition_errors,
    serves_queries,
    transition_error,
)
from app.agents.onboarding_agent import onboarding_plan


def test_manual_steps_follow_the_proposal_to_pilot_path():
    assert can_transition("proposal", "discovery", "manual")
    assert can_transition("discovery", "onboarding", "manual")
    assert can_transition("onboarding", "pilot", "manual")


def test_production_is_reached_only_through_a_release():
    assert not can_transition("pilot", "production", "manual")
    assert "release" in transition_error("pilot", "production", "manual")
    assert can_transition("pilot", "production", "release")
    assert can_transition("change", "production", "release")


def test_retired_is_terminal():
    for target in ("pilot", "production", "suspended"):
        assert not can_transition("retired", target, "manual")
        assert not can_transition("retired", target, "release")


def test_retirement_is_only_possible_from_serving_or_paused_states():
    assert can_transition("production", "retired", "retirement")
    assert can_transition("pilot", "retired", "retirement")
    assert not can_transition("proposal", "retired", "retirement")
    assert not can_transition("onboarding", "retired", "retirement")


def test_model_change_moves_production_to_change_and_back_by_release():
    assert can_transition("production", "change", "model_change")
    assert not can_transition("production", "change", "manual")


def test_only_pilot_change_and_production_serve_queries():
    assert serves_queries("pilot") and serves_queries("production") and serves_queries("change")
    assert not serves_queries("suspended") and not serves_queries("retired") and not serves_queries("onboarding")


def test_pilot_needs_a_source_and_an_ingested_document():
    assert manual_precondition_errors("onboarding", "pilot", active_sources=0, documents=0) == [
        "register at least one source before entering pilot", "ingest at least one document before entering pilot"]
    assert manual_precondition_errors("onboarding", "pilot", active_sources=1, documents=3) == []


def test_onboarding_plan_marks_stages_and_lead_time():
    created = datetime(2026, 10, 1, tzinfo=timezone.utc)
    launched = created + timedelta(days=12)
    domain = {"domain_id": "hr", "lifecycle_state": "production", "service_tier": "critical_production",
              "created_at": created, "launched_at": launched}
    sources = [{"authoritative_owner": "Priya Shah"}, {"authoritative_owner": ""}]
    plan = onboarding_plan(domain=domain, sources=sources, releases=[], now=created + timedelta(days=50))
    status = {s["key"]: s["status"] for s in plan["stages"]}
    assert status["production"] == "active"
    assert status["proposal"] == status["discovery"] == status["pilot"] == "done"
    assert status["retired"] == "todo"
    assert plan["lead_time_days"] == 12.0
    assert plan["source_accountability_pct"] == 50.0


def test_onboarding_plan_for_unlaunched_domain_measures_to_now():
    created = datetime(2026, 12, 1, tzinfo=timezone.utc)
    domain = {"domain_id": "x", "lifecycle_state": "onboarding", "service_tier": "standard_production",
              "created_at": created, "launched_at": None}
    plan = onboarding_plan(domain=domain, sources=[], releases=[], now=created + timedelta(days=3))
    assert plan["lead_time_days"] == 3.0
    assert plan["lead_time_basis"].startswith("proposal to now")
