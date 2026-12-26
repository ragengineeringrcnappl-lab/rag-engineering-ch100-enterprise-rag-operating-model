"""The seven release gates (PRD section 5, item 6). Each test changes one thing and checks that exactly
the gate it belongs to fails. Gates run on the same fixtures the bootstrap uses."""

from app.agents.release_gate_agent import all_passed, evaluate_gates
from app.agents.service_tier_agent import tier_targets

OWNED = {"source_id": "sop-x", "authoritative_owner": "Dana Harris", "classification": "internal",
         "retention_policy": "3 years", "deletion_contract": "remove in 24 h", "freshness": "fresh"}
DOMAIN = {"embedding_model": "local-hash-1536", "eval_thresholds": {}, "monthly_budget_usd": 1000.0}
RELEASE = {"product_version": "1.0.0", "corpus_version": "corpus-a", "index_version": "idx-a",
           "cost_review": {"estimated_monthly_usd": 600.0, "reviewed_by": "Diego Alvarez"},
           "on_call_owner": "Nia Gordon", "dashboards_url": "http://localhost:8209/#slo",
           "rollback_plan": "Re-activate the previous release and re-run ingestion."}
GOOD_EVAL = {"domain_id": "store_ops", "sources_indexed": 1, "corpus_version": "corpus-a", "index_version": "idx-a",
             "embedding_model": "local-hash-1536", "hit_rate": 1.0, "refusal_accuracy": 1.0,
             "groundedness": 0.95, "p95_latency_ms": 120.0, "cross_domain_probes": 2,
             "cross_domain_denied": 2, "cross_domain_leaks": 0, "restricted_probe_total": 0,
             "restricted_probe_clean": 0}
TIER = tier_targets("critical_production")


def gates(sources=None, release=None, evaluation=None, domain=None, tier=TIER):
    return evaluate_gates(domain={**DOMAIN, **(domain or {})}, sources=sources if sources is not None else [OWNED],
                          release={**RELEASE, **(release or {})}, evaluation={**GOOD_EVAL, **(evaluation or {})},
                          tier_targets=tier)


def failed(result):
    return {g["gate"] for g in result if not g["passed"]}


def test_all_gates_pass_on_a_clean_release():
    result = gates()
    assert len(result) == 7
    assert all_passed(result)
    assert [g["gate"] for g in result] == ["source_quality", "access_control", "evaluation", "security",
                                           "slo", "cost", "operational_readiness"]


def test_source_without_owner_fails_source_quality_only():
    result = gates(sources=[{**OWNED, "authoritative_owner": ""}])
    assert failed(result) == {"source_quality"}


def test_corpus_changed_after_evaluation_fails_source_quality():
    assert failed(gates(release={"corpus_version": "corpus-b"})) == {"source_quality"}


def test_unindexed_source_fails_source_quality():
    assert "source_quality" in failed(gates(sources=[OWNED, {**OWNED, "source_id": "sop-y"}]))


def test_stale_source_is_a_warning_not_a_failure():
    result = gates(sources=[{**OWNED, "freshness": "stale"}])
    assert all_passed(result)
    assert "stale" in next(g for g in result if g["gate"] == "source_quality")["detail"]


def test_cross_domain_leak_fails_access_control():
    assert failed(gates(evaluation={"cross_domain_leaks": 1, "cross_domain_denied": 1})) == {"access_control"}


def test_too_few_cross_domain_probes_fails_access_control():
    assert failed(gates(evaluation={"cross_domain_probes": 1, "cross_domain_denied": 1})) == {"access_control"}


def test_evaluated_model_different_from_registered_fails_evaluation():
    result = gates(evaluation={"embedding_model": "text-embedding-3-large"})
    assert failed(result) == {"evaluation"}
    assert "DIFFERS" in next(g for g in result if g["gate"] == "evaluation")["detail"]


def test_index_version_mismatch_fails_evaluation():
    assert failed(gates(evaluation={"index_version": "idx-z"})) == {"evaluation"}


def test_low_hit_rate_fails_evaluation_against_domain_threshold():
    assert failed(gates(evaluation={"hit_rate": 0.5})) == {"evaluation"}
    assert failed(gates(domain={"eval_thresholds": {"hit_rate_min": 0.4}}, evaluation={"hit_rate": 0.5})) == set()


def test_refusal_below_one_fails_evaluation_by_default():
    assert failed(gates(evaluation={"refusal_accuracy": 0.5})) == {"evaluation"}


def test_groundedness_below_tier_fails_evaluation():
    assert failed(gates(evaluation={"groundedness": 0.85}, tier=tier_targets("standard_production"))) == set()
    assert failed(gates(evaluation={"groundedness": 0.85})) == {"evaluation"}


def test_restricted_source_citation_in_public_probe_fails_security():
    sources = [OWNED, {**OWNED, "source_id": "hr-pay", "classification": "restricted"}]
    result = gates(sources=sources, evaluation={"sources_indexed": 2, "restricted_probe_total": 2, "restricted_probe_clean": 1})
    assert failed(result) == {"security"}


def test_restricted_sources_without_probes_fail_security():
    sources = [{**OWNED, "classification": "restricted"}]
    assert failed(gates(sources=sources, evaluation={"restricted_probe_total": 0})) == {"security"}


def test_no_restricted_sources_means_security_is_not_applicable():
    assert "security" not in failed(gates())


def test_p95_over_tier_target_fails_slo():
    assert failed(gates(evaluation={"p95_latency_ms": 900.0})) == {"slo"}
    assert failed(gates(evaluation={"p95_latency_ms": 900.0}, tier=tier_targets("standard_production"))) == set()


def test_estimate_over_budget_fails_cost():
    assert failed(gates(release={"cost_review": {"estimated_monthly_usd": 1200.0, "reviewed_by": "x"}})) == {"cost"}


def test_unreviewed_cost_fails_cost():
    assert failed(gates(release={"cost_review": {"estimated_monthly_usd": 100.0}})) == {"cost"}


def test_missing_on_call_or_rollback_fails_operational_readiness():
    assert failed(gates(release={"on_call_owner": ""})) == {"operational_readiness"}
    assert failed(gates(release={"rollback_plan": ""})) == {"operational_readiness"}
    assert failed(gates(release={"dashboards_url": "dashboard"})) == {"operational_readiness"}
