"""Release gates (PRD section 5, item 6). Seven gates run at submission against the fixed evaluation run.

  1 source_quality        every source has an owner, retention and deletion contract; every source is indexed;
                          the corpus version in the release equals the one that was evaluated.
  2 access_control        cross-domain probes were all denied and none leaked.
  3 evaluation            the evaluated embedding model equals the domain's registered model (model/index
                          drift), the index version matches, hit rate and refusal accuracy meet the domain
                          thresholds, and groundedness meets the service tier.
  4 security              restricted sources never appear in answers asked at the public classification.
  5 slo                   p95 latency meets the service tier target.
  6 cost                  the estimated monthly cost fits the cost centre budget and FinOps reviewed it.
  7 operational_readiness on-call owner, dashboards, and a rollback plan are named.

Approvals are a separate step (RACI, raci_agent.py); they are not gates.
"""

from __future__ import annotations

from typing import Any

DEFAULT_THRESHOLDS = {"hit_rate_min": 0.75, "refusal_accuracy_min": 1.0}
VALID_CLASSIFICATIONS = {"public", "internal", "restricted"}


def _gate(key: str, label: str, passed: bool, detail: str) -> dict[str, Any]:
    return {"gate": key, "label": label, "passed": bool(passed), "detail": detail}


def evaluate_gates(
    *,
    domain: dict[str, Any],
    sources: list[dict[str, Any]],
    release: dict[str, Any],
    evaluation: dict[str, Any],
    tier_targets: dict[str, Any],
) -> list[dict[str, Any]]:
    gates: list[dict[str, Any]] = []
    thresholds = {**DEFAULT_THRESHOLDS, **(domain.get("eval_thresholds") or {})}
    restricted_present = any(s["classification"] == "restricted" for s in sources)
    stale = [s["source_id"] for s in sources if s.get("freshness") == "stale"]

    # 1 source quality
    incomplete = [
        s["source_id"] for s in sources
        if not (s.get("authoritative_owner") and s.get("retention_policy") and s.get("deletion_contract"))
        or s.get("classification") not in VALID_CLASSIFICATIONS
    ]
    indexed = evaluation.get("sources_indexed", 0)
    corpus_ok = evaluation.get("corpus_version") == release.get("corpus_version")
    passed = len(sources) >= 1 and not incomplete and indexed == len(sources) and corpus_ok
    detail = (
        f"{len(sources)} sources registered, {indexed} indexed, corpus {evaluation.get('corpus_version')}"
        + (f"; incomplete records: {incomplete}" if incomplete else "")
        + (f"; stale (warning only): {stale}" if stale else "")
        + ("" if corpus_ok else "; corpus version differs from the evaluated corpus")
    )
    gates.append(_gate("source_quality", "Source quality", passed, detail))

    # 2 access control (cross-domain probes)
    probes = evaluation.get("cross_domain_probes", 0)
    denied = evaluation.get("cross_domain_denied", 0)
    leaks = evaluation.get("cross_domain_leaks", 0)
    gates.append(_gate(
        "access_control", "Access control (cross-domain)",
        probes >= 2 and denied == probes and leaks == 0,
        f"{denied} of {probes} cross-domain probes denied; {leaks} leaks",
    ))

    # 3 evaluation (includes model/index drift)
    model_ok = evaluation.get("embedding_model") == domain["embedding_model"]
    index_ok = evaluation.get("index_version") == release.get("index_version")
    hit_ok = evaluation.get("hit_rate", 0) >= thresholds["hit_rate_min"]
    refusal_ok = evaluation.get("refusal_accuracy", 0) >= thresholds["refusal_accuracy_min"]
    ground_ok = evaluation.get("groundedness", 0) >= tier_targets["groundedness_min"]
    passed = model_ok and index_ok and hit_ok and refusal_ok and ground_ok
    gates.append(_gate(
        "evaluation", "Evaluation and model/index drift", passed,
        (
            f"model {evaluation.get('embedding_model')} "
            f"({'matches' if model_ok else 'DIFFERS FROM'} registered {domain['embedding_model']}); "
            f"hit rate {evaluation.get('hit_rate', 0):.2f} (min {thresholds['hit_rate_min']:.2f}); "
            f"refusal accuracy {evaluation.get('refusal_accuracy', 0):.2f} (min {thresholds['refusal_accuracy_min']:.2f}); "
            f"groundedness {evaluation.get('groundedness', 0):.2f} (min {tier_targets['groundedness_min']:.2f})"
            + ("" if index_ok else "; index version does not match the release")
        ),
    ))

    # 4 security (restricted content protection)
    if not restricted_present:
        gates.append(_gate("security", "Security (restricted content)", True, "no restricted sources: not applicable"))
    else:
        total = evaluation.get("restricted_probe_total", 0)
        clean = evaluation.get("restricted_probe_clean", 0)
        gates.append(_gate(
            "security", "Security (restricted content)", total > 0 and total == clean,
            f"{clean} of {total} public-classification probes returned no restricted citation",
        ))

    # 5 SLO
    p95 = evaluation.get("p95_latency_ms", float("inf"))
    gates.append(_gate(
        "slo", "SLO test (latency)", p95 <= tier_targets["p95_latency_ms"],
        f"p95 {p95:.0f} ms against a {tier_targets['p95_latency_ms']} ms tier target",
    ))

    # 6 cost
    review = release.get("cost_review") or {}
    estimate = float(review.get("estimated_monthly_usd", 0) or 0)
    budget = float(domain["monthly_budget_usd"])
    reviewed = bool(review.get("reviewed_by"))
    gates.append(_gate(
        "cost", "Cost review", 0 < estimate <= budget and reviewed,
        f"estimate ${estimate:,.2f} against a ${budget:,.2f} cost centre budget; reviewed by {review.get('reviewed_by') or 'nobody'}",
    ))

    # 7 operational readiness
    ready = bool(release.get("on_call_owner")) and str(release.get("dashboards_url", "")).startswith("http") \
        and bool(release.get("rollback_plan"))
    gates.append(_gate(
        "operational_readiness", "Operational readiness", ready,
        "on-call owner, dashboards and rollback plan are named" if ready else "missing on-call owner, dashboard URL or rollback plan",
    ))
    return gates


def all_passed(gates: list[dict[str, Any]]) -> bool:
    return all(g["passed"] for g in gates)
