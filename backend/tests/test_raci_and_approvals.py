"""RACI (PRD section 6): which approvals a release and a retirement need, and the matrix shape."""

from app.agents import raci_agent
from app.agents.raci_agent import missing_approvals, required_release_approvers, required_retirement_approvers


def test_every_raci_row_covers_all_five_roles_with_one_accountable_or_none():
    assert set(raci_agent.ROLES) == {"platform", "domain_owner", "data_steward", "security", "evaluation_lead"}
    for activity, row in raci_agent.RACI.items():
        assert set(row) == set(raci_agent.ROLES), activity
        assert any("A" in v for v in row.values()), f"{activity} has no accountable role"


def test_product_release_row_matches_the_prd():
    row = raci_agent.owner_of("product_release")
    assert row == {"platform": "R", "domain_owner": "A", "data_steward": "C", "security": "C", "evaluation_lead": "R"}


def test_standard_release_needs_domain_owner_platform_eval_and_finops():
    req = required_release_approvers(domain_id="supply_chain", service_tier="standard_production",
                                     has_restricted_sources=False)
    assert req == ["domain_owner:supply_chain", "platform_owner", "evaluation_lead", "finops"]


def test_critical_tier_adds_security_sign_off():
    req = required_release_approvers(domain_id="store_ops", service_tier="critical_production",
                                     has_restricted_sources=False)
    assert "security_lead" in req


def test_restricted_sources_add_security_sign_off_even_on_standard_tier():
    req = required_release_approvers(domain_id="hr", service_tier="standard_production", has_restricted_sources=True)
    assert "security_lead" in req


def test_retirement_needs_domain_owner_platform_and_steward():
    assert required_retirement_approvers(domain_id="loyalty_pilot") == [
        "domain_owner:loyalty_pilot", "platform_owner", "data_steward:loyalty_pilot"]


def test_missing_approvals_lists_only_what_is_still_pending():
    assert missing_approvals(["a", "b", "c"], ["b"]) == ["a", "c"]
    assert missing_approvals(["a"], ["a", "x"]) == []


def test_unknown_activity_raises():
    try:
        raci_agent.owner_of("unknown")
    except KeyError:
        return
    raise AssertionError("expected KeyError")
