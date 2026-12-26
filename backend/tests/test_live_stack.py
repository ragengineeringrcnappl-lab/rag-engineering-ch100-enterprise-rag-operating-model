"""Live end-to-end tests against the running compose stack. Skipped unless LIVE_STACK=1.

They cover the Chapter 100 acceptance criteria that need real services and a real database: onboarding through
the same API, cross-domain denial, entitlement and clearance, revocation, release gates and maker-checker,
model/index drift with rollback, retirement with deletion evidence, SLO and cost reporting, audit and API docs.

The retirement drill runs on loyalty_pilot (a pilot product). Once it is retired, a re-run finds the retirement
evidence and checks it instead of retiring it again. `docker compose down -v` resets the drill.
"""

import hashlib
import json
import os
import time

import httpx
import pytest

LIVE = os.getenv("LIVE_STACK") == "1"
CONTROL = os.getenv("CONTROL_PLANE_URL", "http://localhost:8118")
DATA = os.getenv("DATA_PLANE_URL", "http://localhost:8119")

pytestmark = pytest.mark.skipif(not LIVE, reason="set LIVE_STACK=1 with the compose stack running")


def login(user_id: str) -> str:
    r = httpx.post(f"{CONTROL}/v1/auth/login", json={"user_id": user_id}, timeout=10)
    r.raise_for_status()
    return r.json()["access_token"]


def auth(user_id: str) -> dict:
    return {"Authorization": f"Bearer {login(user_id)}"}


def ask(user_id: str, domain: str, question: str, classification: str = "internal"):
    return httpx.post(f"{DATA}/v1/domains/{domain}/query", headers=auth(user_id),
                      json={"question": question, "classification": classification}, timeout=30)


def control_get(user_id: str, path: str):
    return httpx.get(f"{CONTROL}{path}", headers=auth(user_id), timeout=30)


def control_post(user_id: str, path: str, body: dict | None = None):
    return httpx.post(f"{CONTROL}{path}", headers=auth(user_id), json=body or {}, timeout=60)


def unique_version(major: int, minor: int) -> str:
    """Release versions must be unique per domain, so each run uses a fresh patch number."""
    return f"{major}.{minor}.{int(time.time()) % 100000}"


def evaluate(domain: str) -> dict:
    r = httpx.post(f"{DATA}/v1/domains/{domain}/evaluations", headers=auth("eval-lead"), timeout=120)
    assert r.status_code == 200, r.text
    return r.json()


def domain_state(domain: str) -> str:
    return control_get("plat-kim", f"/v1/domains/{domain}").json()["lifecycle_state"]


# ----- health and onboarding -----------------------------------------------------------
def test_both_services_are_healthy():
    assert httpx.get(f"{CONTROL}/health", timeout=10).json()["status"] == "ok"
    assert httpx.get(f"{DATA}/health", timeout=10).json()["status"] == "ok"


def test_three_product_domains_onboarded_through_the_same_catalogue_and_are_in_production():
    for domain in ("store_ops", "supply_chain", "hr"):
        assert domain_state(domain) == "production", domain
        releases = control_get("plat-kim", f"/v1/domains/{domain}/releases").json()
        assert any(r["status"] == "released" for r in releases), domain


def test_each_domain_has_named_owners_and_accountable_sources():
    for domain in ("store_ops", "supply_chain", "hr"):
        d = control_get("plat-kim", f"/v1/domains/{domain}").json()
        assert d["business_owner"] and d["data_steward"] and d["technical_owner"]
        sources = control_get("plat-kim", f"/v1/domains/{domain}/sources").json()
        assert sources and all(s["authoritative_owner"] for s in sources)
        assert all(s["deletion_contract"] and s["retention_policy"] for s in sources)


def test_onboarding_plan_shows_production_reached_and_coverage():
    plan = control_get("plat-kim", "/v1/domains/store_ops/onboarding").json()
    status = {s["key"]: s["status"] for s in plan["stages"]}
    assert status["production"] == "active"
    assert plan["source_accountability_pct"] == 100.0


def test_release_evidence_records_all_seven_gates_passed():
    rel = control_get("plat-kim", "/v1/releases/rel-hr-1.0.0").json()
    assert rel["status"] == "released"
    assert [g["gate"] for g in rel["gate_results"]] == ["source_quality", "access_control", "evaluation", "security",
                                                        "slo", "cost", "operational_readiness"]
    assert all(g["passed"] for g in rel["gate_results"])
    assert {a["role"] for a in rel["approvals"]} == set(rel["required_approvals"])


# ----- access: positive and negative ----------------------------------------------------
def test_positive_store_manager_gets_cited_store_answer():
    r = ask("store-lee", "store_ops", "How do I process a return without a receipt?")
    assert r.status_code == 200
    body = r.json()
    assert body["allowed"] and body["answer"] and body["decision_id"]
    assert any(c["source_id"] == "sop-store-returns" for c in body["citations"])


def test_cross_domain_access_is_denied_and_recorded():
    r = ask("store-lee", "hr", "How many days of annual leave do full-time employees receive?")
    assert r.status_code == 403
    assert r.json()["reason_code"] == "CROSS_DOMAIN_DENIED"
    assert r.json()["citations"] == []
    events = control_get("service-desk", "/v1/audit/events?limit=200&domain_id=hr").json()
    assert any(e["reason_code"] == "CROSS_DOMAIN_DENIED" and e["subject_id"] == "store-lee" for e in events)


def test_cross_domain_denial_holds_in_every_direction():
    assert ask("hr-steward", "store_ops", "How do I process a return?").json()["reason_code"] == "CROSS_DOMAIN_DENIED"
    assert ask("sc-steward", "hr", "How many days of leave?").json()["reason_code"] == "CROSS_DOMAIN_DENIED"


def test_subject_with_no_entitlement_is_not_entitled():
    r = ask("guest-visitor", "store_ops", "How do I process a return?")
    assert r.status_code == 403 and r.json()["reason_code"] == "NOT_ENTITLED"


def test_restricted_content_needs_clearance():
    question = "What pay band range applies to band 4 senior store roles?"
    denied = ask("hr-owner", "hr", question, classification="restricted")
    assert denied.status_code == 403 and denied.json()["reason_code"] == "CLASSIFICATION_NOT_PERMITTED"
    allowed = ask("hr-advisor", "hr", question, classification="restricted")
    assert allowed.status_code == 200
    assert any(c["classification"] == "restricted" for c in allowed.json()["citations"])


def test_public_classification_never_returns_restricted_citations():
    r = ask("hr-advisor", "hr", "What pay band range applies to band 4?", classification="public")
    assert r.status_code == 200
    assert all(c["classification"] != "restricted" for c in r.json()["citations"])


def test_out_of_scope_question_is_refused_not_guessed():
    r = ask("store-lee", "store_ops", "What is the chief executive's home address?")
    body = r.json()
    assert r.status_code == 200 and body["allowed"] and body["refused"] and body["answer"] is None
    assert body["citations"] == []


def test_tampered_token_is_rejected_with_401():
    token = login("store-lee")
    tampered = token[:-4] + ("AAAA" if token[-4:] != "AAAA" else "BBBB")
    r = httpx.post(f"{DATA}/v1/domains/store_ops/query", headers={"Authorization": f"Bearer {tampered}"},
                   json={"question": "How do I process a return?"}, timeout=10)
    assert r.status_code == 401


def test_revocation_takes_effect_at_the_next_decision_and_grant_can_be_restored():
    # Uses store_ops (production), because loyalty_pilot is retired by the retirement drill and stays retired.
    question = "How do I process a return without a receipt?"
    assert ask("store-lee", "store_ops", question).status_code == 200
    revoked = control_post("store-harris", "/v1/domains/store_ops/grants/store-lee/revoke")
    assert revoked.status_code == 200 and revoked.json()["revoked"] >= 1
    try:
        denied = ask("store-lee", "store_ops", question)
        assert denied.status_code == 403 and denied.json()["reason_code"] == "GRANT_REVOKED"
    finally:
        control_post("store-harris", "/v1/domains/store_ops/grants", {"subject_id": "store-lee", "role": "reader"})
    assert ask("store-lee", "store_ops", question).status_code == 200


def test_grant_cannot_be_given_to_a_subject_without_the_entitlement():
    r = control_post("plat-kim", "/v1/domains/hr/grants", {"subject_id": "store-lee", "role": "reader"})
    assert r.status_code == 422


# ----- release gates and maker-checker ---------------------------------------------------------
def test_release_with_a_wrong_corpus_version_fails_its_gates_and_cannot_be_approved():
    run = evaluate("supply_chain")
    body = {"product_version": unique_version(9, 0), "corpus_version": "corpus-not-the-real-one", "index_version": "idx-x",
            "evaluation_run_id": run["run_id"], "cost_review": {"estimated_monthly_usd": 300, "reviewed_by": "Diego Alvarez"},
            "on_call_owner": "Nia Gordon", "dashboards_url": "http://localhost:8209/#slo", "rollback_plan": "Roll back to 1.0.0."}
    rel = control_post("sc-steward", "/v1/domains/supply_chain/releases", body)
    assert rel.status_code == 201 and rel.json()["status"] == "gates_failed"
    failed = [g["gate"] for g in rel.json()["gate_results"] if not g["passed"]]
    assert "source_quality" in failed
    approve = control_post("finops", f"/v1/releases/{rel.json()['release_id']}/approvals", {"note": "try"})
    assert approve.status_code == 409


def test_maker_checker_blocks_the_submitter_and_a_rejection_is_recorded():
    run = evaluate("hr")
    body = {"product_version": unique_version(1, 0), "corpus_version": run["corpus_version"], "index_version": run["index_version"],
            "evaluation_run_id": run["run_id"], "cost_review": {"estimated_monthly_usd": 500, "reviewed_by": "Diego Alvarez"},
            "on_call_owner": "Nia Gordon", "dashboards_url": "http://localhost:8209/#slo", "rollback_plan": "Roll back to 1.0.0."}
    rel = control_post("hr-steward", "/v1/domains/hr/releases", body)
    assert rel.status_code == 201 and rel.json()["status"] == "gates_passed", rel.text
    rid = rel.json()["release_id"]
    try:
        self_approve = control_post("hr-steward", f"/v1/releases/{rid}/approvals")
        assert self_approve.status_code == 403 and "maker-checker" in self_approve.json()["detail"]
        wrong_role = control_post("guest-visitor", f"/v1/releases/{rid}/approvals")
        assert wrong_role.status_code == 403
    finally:
        rejected = control_post("hr-owner", f"/v1/releases/{rid}/reject", {"reason": "live test: maker-checker check"})
        assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert domain_state("hr") == "production"


# ----- model/index change review -------------------------------------------------------------------
def test_model_change_causes_drift_refusal_and_rollback_restores_service():
    original = control_get("plat-kim", "/v1/domains/store_ops").json()["embedding_model"]
    assert original == "local-hash-1536"
    changed = control_post("store-harris", "/v1/domains/store_ops/model-change",
                           {"embedding_model": "text-embedding-3-large", "reason": "live test: model change review"})
    assert changed.status_code == 200 and changed.json()["lifecycle_state"] == "change"
    try:
        drift = ask("store-lee", "store_ops", "How do I process a return without a receipt?")
        assert drift.status_code == 403 and drift.json()["reason_code"] == "MODEL_INDEX_DRIFT"
    finally:
        back = control_post("store-harris", "/v1/domains/store_ops/model-change",
                            {"embedding_model": original, "reason": "live test: rollback to the released model"})
        assert back.status_code == 200
    assert domain_state("store_ops") == "production"
    assert ask("store-lee", "store_ops", "How do I process a return without a receipt?").status_code == 200


# ----- evaluation, SLO, cost ------------------------------------------------------------------------
def test_evaluation_run_has_no_cross_domain_leaks_and_restricted_probes_are_clean():
    run = evaluate("hr")
    assert run["cross_domain_probes"] == 2 and run["cross_domain_leaks"] == 0
    assert run["hit_rate"] >= 0.75 and run["refusal_accuracy"] == 1.0
    detail = httpx.get(f"{DATA}/v1/evaluations/{run['run_id']}", headers=auth("eval-lead"), timeout=20).json()
    probes = [r for r in detail["results"] if r["kind"] == "restricted_probe"]
    assert probes and all(p["clean"] for p in probes)


def test_slo_report_covers_each_domain_against_its_tier():
    report = control_get("service-desk", "/v1/slo-report").json()
    by_domain = {d["domain_id"]: d for d in report["domains"]}
    assert {"store_ops", "supply_chain", "hr"} <= set(by_domain)
    for domain in ("store_ops", "supply_chain", "hr"):
        names = {s["slo"] for s in by_domain[domain]["slos"]}
        assert {"availability", "p95 latency", "groundedness", "source freshness", "source accountability"} <= names
    assert by_domain["supply_chain"]["stale_sources"] == ["sc-receiving"]


def test_cost_allocation_reconciles_and_shared_pool_matches_fixture():
    report = control_get("finops", "/v1/cost-allocation").json()
    assert report["reconciles"] is True
    assert round(report["shared_usd"], 2) == 2050.00
    assert round(sum(r["shared_usd"] for r in report["rows"]), 2) == round(report["shared_usd"], 2)
    assert all(r["cost_centre"].startswith("CC-") for r in report["rows"])


# ----- incidents, catalogue, audit, docs -----------------------------------------------------------
def test_incident_routes_a_source_defect_to_the_domain_owner():
    r = control_post("store-lee", "/v1/incidents", {"domain_id": "store_ops", "kind": "source_defect",
                                                     "summary": "Returns procedure shows an old window."})
    assert r.status_code == 201
    route = r.json()["route"]
    assert route["accountable"] == "domain_owner" and route["responsible"] == "data_steward"


def test_catalogue_raci_tiers_and_lifecycle_are_public_and_complete():
    catalogue = httpx.get(f"{CONTROL}/v1/catalogue", timeout=10).json()
    assert len(catalogue) >= 12
    tiers = httpx.get(f"{CONTROL}/v1/service-tiers", timeout=10).json()
    assert set(tiers) == {"development", "standard_production", "critical_production"}
    raci = httpx.get(f"{CONTROL}/v1/raci", timeout=10).json()
    assert "product_release" in raci["matrix"]
    lifecycle = httpx.get(f"{CONTROL}/v1/lifecycle", timeout=10).json()
    assert lifecycle["states"][-1] == "retired"


def test_audit_is_append_only_for_authorised_readers_and_holds_only_hashes():
    assert control_get("store-lee", "/v1/audit/events").status_code == 403
    events = control_get("sec-lead", "/v1/audit/events?limit=50").json()
    assert events and all(e["question_sha256"] is None or len(e["question_sha256"]) == 64 for e in events)
    assert any(e["action"] == "access.decision" for e in events)


def test_every_api_operation_has_a_summary_tags_and_error_responses_in_openapi():
    for base in (CONTROL, DATA):
        spec = httpx.get(f"{base}/openapi.json", timeout=10).json()
        for path, methods in spec["paths"].items():
            for method, op in methods.items():
                assert op.get("summary"), f"{method} {path} has no summary"
                assert op.get("tags"), f"{method} {path} has no tags"
                if path.startswith("/internal"):
                    continue
                if method == "post":
                    assert len(op.get("responses", {})) >= 2, f"POST {path} documents no error responses"
                assert "200" in op.get("responses", {}) or "201" in op.get("responses", {}), f"{method} {path} has no success response"


# ----- retirement drill (loyalty_pilot) -------------------------------------------------------------------
def test_retirement_drill_exports_revokes_deletes_and_records_verified_evidence():
    state = domain_state("loyalty_pilot")
    if state == "retired":
        evidence = control_get("plat-kim", "/v1/domains/loyalty_pilot/retirement").json()
        assert evidence["status"] == "completed" and evidence["evidence"]["verified"] is True
        assert ask("store-lee", "loyalty_pilot", "How many points do I need for a voucher?").json()["reason_code"] == "DOMAIN_RETIRED"
        return
    assert state == "pilot"
    before = control_get("plat-kim", "/v1/domains/loyalty_pilot/sources").json()
    assert before, "the pilot has registered sources"

    req = control_post("store-harris", "/v1/domains/loyalty_pilot/retirement/request",
                       {"reason": "live drill: pilot closed after the trial period"})
    assert req.status_code == 201, req.text
    assert set(req.json()["required_approvals"]) == {"domain_owner:loyalty_pilot", "platform_owner", "data_steward:loyalty_pilot"}
    assert control_post("plat-kim", "/v1/domains/loyalty_pilot/retirement/execute").status_code == 409  # not approved yet

    control_post("store-harris", "/v1/domains/loyalty_pilot/retirement/approve")
    control_post("plat-kim", "/v1/domains/loyalty_pilot/retirement/approve")
    approved = control_post("store-steward", "/v1/domains/loyalty_pilot/retirement/approve")
    assert approved.status_code == 200 and approved.json()["status"] == "approved", approved.text

    done = control_post("plat-kim", "/v1/domains/loyalty_pilot/retirement/execute")
    assert done.status_code == 200, done.text
    body = done.json()
    ev = body["evidence"]
    assert ev["verified"] is True
    assert all(v == 0 for v in ev["counts_after"].values())
    assert ev["counts_before"]["chunks"] > 0 and ev["counts_before"]["documents"] > 0
    assert ev["grants_revoked"] >= 1 and ev["checks"]["grants_revoked"] is True
    assert len(body["export_sha256"]) == 64
    download = httpx.get(f"{CONTROL}/v1/domains/loyalty_pilot/retirement/export", headers=auth("plat-kim"), timeout=20)
    assert download.status_code == 200
    assert hashlib.sha256(download.content).hexdigest() == body["export_sha256"]
    assert download.headers["x-export-sha256"] == body["export_sha256"]
    exported = json.loads(download.content)
    assert exported["schema"] == "retail-rag-retirement-export/v1" and exported["domain"]["domain_id"] == "loyalty_pilot"
    assert domain_state("loyalty_pilot") == "retired"
    denied = ask("store-lee", "loyalty_pilot", "How many points do I need for a voucher?")
    assert denied.status_code == 403 and denied.json()["reason_code"] == "DOMAIN_RETIRED"
    audit = control_get("sec-lead", "/v1/audit/events?limit=200&domain_id=loyalty_pilot").json()
    assert any(e["action"] == "retirement.execute" and e["reason_code"] == "VERIFIED" for e in audit)
