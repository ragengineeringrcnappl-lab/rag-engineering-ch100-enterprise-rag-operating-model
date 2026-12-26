"""Access decisions (control plane). Each test names one rule from the PRD's cross-domain and lifecycle requirements."""

from app.agents.policy_agent import allowed_classes, evaluate_access

from tests.helpers import DOMAIN_STORE, NOW, request, subject

TTL, HIGH_TTL = 300, 60


def decide(roles, *, domain=DOMAIN_STORE, domain_id="store_ops", classification="public", grant=True):
    return evaluate_access(domain=domain, subject=subject(*roles), request=request(domain_id, classification),
                           grant_active=grant, now=NOW, decision_ttl_seconds=TTL, high_risk_ttl_seconds=HIGH_TTL)


def test_entitled_reader_is_allowed_with_budgets_and_versions():
    d = decide(["reader:store_ops"], classification="internal")
    assert d.allow and d.reason_code == "ALLOWED"
    assert d.allowed_classifications == ["public", "internal"]
    assert (d.embedding_model, d.index_version, d.corpus_version) == ("local-hash-1536", "idx-a", "corpus-a")
    assert d.max_input_tokens == 800  # high-risk domain gets the smaller budget


def test_cross_domain_reader_is_denied_as_cross_domain():
    d = decide(["reader:hr"], domain_id="store_ops")
    assert not d.allow and d.reason_code == "CROSS_DOMAIN_DENIED"


def test_subject_with_no_reader_role_is_not_entitled():
    d = decide([], domain_id="store_ops")
    assert not d.allow and d.reason_code == "NOT_ENTITLED"


def test_missing_domain_is_denied():
    d = evaluate_access(domain=None, subject=subject("reader:store_ops"), request=request(),
                        grant_active=True, now=NOW, decision_ttl_seconds=TTL, high_risk_ttl_seconds=HIGH_TTL)
    assert d.reason_code == "DOMAIN_NOT_FOUND"


def test_retired_suspended_and_not_live_domains_are_refused():
    for state, reason in (("retired", "DOMAIN_RETIRED"), ("suspended", "DOMAIN_SUSPENDED"),
                          ("proposal", "DOMAIN_NOT_LIVE"), ("onboarding", "DOMAIN_NOT_LIVE")):
        d = decide(["reader:store_ops"], domain={**DOMAIN_STORE, "lifecycle_state": state})
        assert d.reason_code == reason, state


def test_pilot_and_change_states_still_serve():
    for state in ("pilot", "change"):
        assert decide(["reader:store_ops"], domain={**DOMAIN_STORE, "lifecycle_state": state}).allow


def test_revoked_grant_denies_even_with_the_role_in_the_token():
    d = decide(["reader:store_ops"], grant=False)
    assert d.reason_code == "GRANT_REVOKED"


def test_restricted_request_needs_clearance():
    d = decide(["reader:store_ops"], classification="restricted")
    assert not d.allow and d.reason_code == "CLASSIFICATION_NOT_PERMITTED"


def test_cleared_reader_gets_restricted_class_only_when_asked():
    d = decide(["reader:store_ops", "clearance:restricted"], classification="restricted")
    assert d.allow and d.allowed_classifications == ["public", "internal", "restricted"]
    public = decide(["reader:store_ops", "clearance:restricted"], classification="public")
    assert public.allowed_classifications == ["public"]


def test_low_risk_domain_gets_longer_ttl_and_larger_budget():
    low = {**DOMAIN_STORE, "risk_tier": "low"}
    d = decide(["reader:store_ops"], domain=low)
    assert d.expires_at - NOW == TTL and d.max_input_tokens == 1200
    h = decide(["reader:store_ops"])
    assert h.expires_at - NOW == HIGH_TTL


def test_allowed_classes_order_is_monotonic():
    assert allowed_classes("public", []) == ["public"]
    assert allowed_classes("internal", []) == ["public", "internal"]
    assert allowed_classes("restricted", ["clearance:restricted"]) == ["public", "internal", "restricted"]
