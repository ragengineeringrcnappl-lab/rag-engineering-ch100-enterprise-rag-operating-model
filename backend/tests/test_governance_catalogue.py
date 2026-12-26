"""Service tiers (PRD item 5), domain registration rules (item 2), incident routing (item 7) and the catalogue (item 1)."""

import pytest

from app.agents.catalogue_agent import catalogue
from app.agents.incident_agent import route_incident
from app.agents.registration_agent import validate_registration
from app.agents.service_tier_agent import SERVICE_TIERS, assign_tier, tier_targets


def test_high_risk_gets_critical_tier():
    tier, why = assign_tier(risk_tier="high", cohort_size=10)
    assert tier == "critical_production" and "High risk" in why[0]


def test_large_cohort_gets_critical_tier_even_when_low_risk():
    assert assign_tier(risk_tier="low", cohort_size=5000)[0] == "critical_production"
    assert assign_tier(risk_tier="low", cohort_size=4999)[0] == "standard_production"


def test_restricted_sources_are_noted_in_the_rationale():
    tier, why = assign_tier(risk_tier="low", cohort_size=10, has_restricted_sources=True)
    assert tier == "standard_production" and any("security sign-off" in w for w in why)


def test_not_for_production_is_development():
    assert assign_tier(risk_tier="high", cohort_size=10, production_intent=False)[0] == "development"


def test_tiers_are_strictly_tighter_from_development_to_critical():
    d, s, c = (SERVICE_TIERS[t] for t in ("development", "standard_production", "critical_production"))
    assert d["availability_pct"] < s["availability_pct"] < c["availability_pct"]
    assert d["p95_latency_ms"] > s["p95_latency_ms"] > c["p95_latency_ms"]
    assert d["groundedness_min"] < s["groundedness_min"] < c["groundedness_min"]
    assert d["on_call"] is False and c["on_call"] is True


def test_unknown_tier_raises():
    with pytest.raises(KeyError):
        tier_targets("gold")


def test_registration_rules():
    good = {"cost_centre": "CC-STORE-100", "embedding_model": "local-hash-1536", "eval_thresholds": {},
            "business_owner": "Dana Harris", "data_steward": "Rafael Ortiz"}
    assert validate_registration(good) == []
    assert validate_registration({**good, "cost_centre": "STORE-100"})
    assert validate_registration({**good, "embedding_model": "gpt-2"})
    assert validate_registration({**good, "eval_thresholds": {"hit_rate_min": 1.5}})
    assert validate_registration({**good, "eval_thresholds": {"speed": 1.0}})
    assert validate_registration({**good, "data_steward": "Dana Harris"})


@pytest.mark.parametrize("kind", ["source_defect", "policy_defect", "platform_incident", "answer_quality_regression"])
def test_every_incident_kind_has_an_accountable_owner_and_escalation(kind):
    route = route_incident(kind, "critical_production")
    assert route["accountable"] and route["responsible"]
    assert route["response_window_minutes"] == 30
    assert len(route["escalation"]) == 3


def test_policy_defect_goes_to_security_not_to_the_domain_alone():
    assert route_incident("policy_defect")["accountable"] == "security_lead"


def test_escalation_clock_follows_the_tier():
    assert route_incident("source_defect", "standard_production")["response_window_minutes"] == 240
    assert route_incident("source_defect", "critical_production")["escalation"][0].endswith("30 minutes")


def test_unknown_incident_kind_raises():
    with pytest.raises(KeyError):
        route_incident("weather")


def test_catalogue_names_an_owner_and_code_for_every_service():
    services = catalogue()
    names = {s["service"] for s in services}
    for required in ("identity", "policy-decision", "source-registry", "ingestion", "retrieval", "generation",
                     "evaluation", "release-gates", "observability", "cost-allocation", "audit", "deployment"):
        assert required in names
    assert all(s["owner_role"] and s["code"] and s["endpoint"] for s in services)
