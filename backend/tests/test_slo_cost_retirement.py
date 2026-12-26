"""SLO reporting (PRD section 9), cost allocation (section 5 item 8; section 10) and retirement evidence (item 10)."""

from datetime import date

from app.agents import cost_allocation_agent as cost
from app.agents import retirement_agent as retire
from app.agents.slo_agent import freshness_status, p95, slo_report
from app.agents.service_tier_agent import tier_targets

TODAY = date(2026, 12, 26)


def test_p95_uses_nearest_rank():
    assert p95([]) == 0.0
    assert p95([10.0]) == 10.0
    assert p95([float(i) for i in range(1, 101)]) == 95.0


def test_freshness_boundary_matches_refresh_slo():
    assert freshness_status(date(2026, 9, 27), 90, TODAY) == "fresh"
    assert freshness_status(date(2026, 9, 26), 90, TODAY) == "stale"


def test_slo_report_marks_each_target_and_lists_stale_sources():
    tier = tier_targets("critical_production")
    rows = [{"reason_code": "ALLOWED", "latency_ms": 300.0, "groundedness": 0.95},
            {"reason_code": "UPSTREAM_ERROR", "latency_ms": 200.0, "groundedness": None}]
    sources = [{"source_id": "a", "authoritative_owner": "Dana Harris", "last_updated": date(2026, 12, 1), "refresh_slo_days": 60},
               {"source_id": "b", "authoritative_owner": "", "last_updated": date(2026, 6, 1), "refresh_slo_days": 60}]
    report = slo_report(tier_targets=tier, query_rows=rows, sources=sources, today=TODAY)
    by = {r["slo"]: r for r in report["slos"]}
    assert by["availability"]["measured"] == 50.0 and by["availability"]["attained"] is False
    assert by["p95 latency"]["attained"] is True
    assert by["groundedness"]["attained"] is True
    assert by["source freshness"]["measured"] == 50.0 and by["source freshness"]["attained"] is False
    assert by["source accountability"]["measured"] == 50.0
    assert report["stale_sources"] == ["b"]
    assert report["total"] == 5 and report["attained"] == 2


def test_slo_report_with_no_traffic_reports_no_data_not_a_pass():
    report = slo_report(tier_targets=tier_targets("standard_production"), query_rows=[], sources=[], today=TODAY)
    avail = next(r for r in report["slos"] if r["slo"] == "availability")
    assert avail["measured"] is None and avail["attained"] is False and avail["note"] == "no data yet"


def test_cost_allocation_reconciles_to_the_cent():
    domains = [
        {"domain_id": "a", "cost_centre": "CC-A", "monthly_budget_usd": 500, "queries": 3, "query_cost_usd": 1.00, "chunks": 2000},
        {"domain_id": "b", "cost_centre": "CC-B", "monthly_budget_usd": 500, "queries": 7, "query_cost_usd": 2.50, "chunks": 1000},
        {"domain_id": "c", "cost_centre": "CC-C", "monthly_budget_usd": 500, "queries": 0, "query_cost_usd": 0.0, "chunks": 0},
    ]
    result = cost.allocate(domains, shared_pool_usd=100.00, storage_rate_per_1k_chunks_month=0.05)
    assert result["reconciles"] is True
    assert round(sum(r["shared_usd"] for r in result["rows"]), 2) == 100.00
    a = next(r for r in result["rows"] if r["domain_id"] == "a")
    b = next(r for r in result["rows"] if r["domain_id"] == "b")
    assert a["shared_usd"] == 30.00 and b["shared_usd"] == 70.00
    assert a["direct_usd"] == 1.10  # 1.00 query cost + 2000 chunks at 0.05 per 1k
    assert result["total_usd"] == round(result["direct_usd"] + result["shared_usd"], 2)


def test_shared_pool_is_split_equally_when_nobody_queried():
    domains = [{"domain_id": d, "cost_centre": "CC", "monthly_budget_usd": 100, "queries": 0,
                "query_cost_usd": 0.0, "chunks": 0} for d in ("a", "b", "c")]
    result = cost.allocate(domains, shared_pool_usd=10.00, storage_rate_per_1k_chunks_month=0.05)
    assert [r["shared_usd"] for r in result["rows"]] == [3.34, 3.33, 3.33]
    assert result["reconciles"]


def test_empty_portfolio_costs_nothing():
    assert cost.allocate([], 100.0, 0.05)["total_usd"] == 0.0


def test_budget_use_percentage():
    result = cost.allocate([{"domain_id": "a", "cost_centre": "CC", "monthly_budget_usd": 100, "queries": 1,
                             "query_cost_usd": 40.0, "chunks": 0}], 0.0, 0.05)
    assert result["rows"][0]["budget_used_pct"] == 40.0


def test_retirement_checklist_blocks_until_approvals_are_recorded():
    steps = retire.retirement_checklist(lifecycle_state="pilot", required=["domain_owner:x", "platform_owner"],
                                        approvals=["platform_owner"])
    by = {s["step"]: s for s in steps}
    assert by["state_allows_retirement"]["passed"] is True
    assert by["approvals_recorded"]["passed"] is False and "domain_owner:x" in by["approvals_recorded"]["detail"]


def test_retirement_from_proposal_is_not_allowed_by_the_checklist():
    steps = retire.retirement_checklist(lifecycle_state="proposal", required=[], approvals=[])
    assert steps[0]["passed"] is False


def test_evidence_is_verified_only_when_everything_is_gone_and_revoked():
    before = {"documents": 4, "chunks": 9, "answer_cache": 2, "query_log": 12}
    good = retire.build_evidence(domain_id="loyalty_pilot", before=before, after={"documents": 0, "chunks": 0,
                                 "answer_cache": 0, "query_log": 0}, grants_revoked=2, grants_active_after=0,
                                 export_path="/app/exports/x.json", export_sha256="ab" * 32, executed_by="plat-kim",
                                 started_at="t0", completed_at="t1", approvals=["domain_owner:x"])
    assert good["verified"] is True and good["purged"] == before
    leftover = retire.build_evidence(domain_id="loyalty_pilot", before=before, after={"documents": 0, "chunks": 3,
                                     "answer_cache": 0, "query_log": 0}, grants_revoked=2, grants_active_after=0,
                                     export_path="/app/exports/x.json", export_sha256="ab" * 32, executed_by="plat-kim",
                                     started_at="t0", completed_at="t1", approvals=[])
    assert leftover["verified"] is False and leftover["checks"]["chunks_deleted"] is False


def test_export_bundle_hash_is_deterministic():
    args = dict(domain={"domain_id": "x", "name": "X"}, sources=[{"source_id": "s"}], releases=[],
                lifecycle=[], grants=[], data_export={"query_aggregate": {"queries": 3}})
    a = retire.export_bundle(**args)
    b = retire.export_bundle(**args)
    assert retire.sha256_hex(a) == retire.sha256_hex(b) and len(retire.sha256_hex(a)) == 64
