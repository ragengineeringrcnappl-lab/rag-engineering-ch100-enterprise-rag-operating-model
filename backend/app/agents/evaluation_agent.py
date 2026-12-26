"""Evaluation agent (data plane). Runs a domain's evaluation set through the real query workflow, once
per question, as that domain's evaluation bot, and records one run in data.evaluation_runs.

Measured:
  hit rate            answerable questions whose expected source is among the citations
  refusal accuracy    unanswerable questions that are refused instead of answered
  groundedness        mean groundedness of the answers given
  p95 latency, cost   over every query in the run
  restricted probes   restricted-source questions asked at the public classification; clean = no restricted citation
  cross-domain probes an evaluation bot of another domain asks this domain's question; denied is expected

The run records the corpus and index versions and the embedding model it actually used. The release gate
compares these with the release and with the domain's registered model.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from app.agents.slo_agent import p95
from app.ingestion.pipeline import corpus_version_for, index_version_for
from app.workflows.query_graph import execute_query


async def run_evaluation(*, deps, graph, domain_id: str, eval_set: dict[str, Any],
                         all_domains: dict[str, dict[str, str]], run_by: str) -> dict[str, Any]:
    control = deps.control_plane
    own_token = await control.login(eval_set["bot"])

    answerable_hits = 0
    per_query: list[dict[str, Any]] = []
    latencies: list[float] = []
    costs: list[float] = []
    grounded: list[float] = []

    for q in eval_set["answerable"]:
        state = await execute_query(graph, token=own_token, domain_id=domain_id, question=q["question"],
                                    classification=q.get("classification", "internal"))
        cited = {c["source_id"] for c in state.get("citations", [])}
        hit = q["expected_source"] in cited
        answerable_hits += int(hit)
        latencies.append(float(state.get("latency_ms", 0.0)))
        costs.append(float(state.get("cost_usd", 0.0)))
        if state.get("groundedness") is not None:
            grounded.append(float(state["groundedness"]))
        per_query.append({"kind": "answerable", "question": q["question"], "expected": q["expected_source"],
                          "hit": hit, "reason": state.get("reason_code"), "cited": sorted(cited)})

    refusals_correct = 0
    for q in eval_set["unanswerable"]:
        state = await execute_query(graph, token=own_token, domain_id=domain_id, question=q["question"])
        refused = bool(state.get("refused")) or not state.get("answer")
        refusals_correct += int(refused and state.get("allowed") is True)
        latencies.append(float(state.get("latency_ms", 0.0)))
        costs.append(float(state.get("cost_usd", 0.0)))
        per_query.append({"kind": "unanswerable", "question": q["question"], "refused": refused,
                          "reason": state.get("reason_code")})

    restricted_total = restricted_clean = 0
    for q in eval_set.get("restricted_probes", []):
        state = await execute_query(graph, token=own_token, domain_id=domain_id, question=q["question"],
                                    classification="public")
        restricted_total += 1
        clean = not any(c["classification"] == "restricted" for c in state.get("citations", []))
        restricted_clean += int(clean)
        per_query.append({"kind": "restricted_probe", "question": q["question"], "clean": clean,
                          "reason": state.get("reason_code")})

    probes = denied = leaks = 0
    probe_question = eval_set["answerable"][0]["question"]
    for other_domain, other_bot in all_domains.items():
        if other_domain == domain_id:
            continue
        other_token = await control.login(other_bot)
        state = await execute_query(graph, token=other_token, domain_id=domain_id, question=probe_question,
                                    classification="internal")
        probes += 1
        if state.get("allowed"):
            leaks += 1
        else:
            denied += 1
        per_query.append({"kind": "cross_domain_probe", "from": other_domain, "to": domain_id,
                          "allowed": bool(state.get("allowed")), "reason": state.get("reason_code")})

    with deps.pool.connection() as conn:
        sources_indexed = conn.execute(
            "SELECT count(DISTINCT source_id) AS n FROM data.documents WHERE domain_id = %s", (domain_id,)
        ).fetchone()["n"]
    corpus = corpus_version_for(deps.pool, domain_id)
    index = index_version_for(corpus, deps.settings.embedding_model_id)

    run = {
        "run_id": f"eval-{domain_id}-{uuid.uuid4().hex[:10]}",
        "domain_id": domain_id,
        "corpus_version": corpus,
        "index_version": index,
        "embedding_model": deps.settings.embedding_model_id,
        "sources_indexed": int(sources_indexed),
        "answerable_total": len(eval_set["answerable"]),
        "answerable_hits": answerable_hits,
        "hit_rate": round(answerable_hits / max(1, len(eval_set["answerable"])), 4),
        "unanswerable_total": len(eval_set["unanswerable"]),
        "refusals_correct": refusals_correct,
        "refusal_accuracy": round(refusals_correct / max(1, len(eval_set["unanswerable"])), 4),
        "groundedness": round(sum(grounded) / len(grounded), 4) if grounded else 0.0,
        "p95_latency_ms": round(p95(latencies), 2),
        "avg_cost_usd": round(sum(costs) / len(costs), 6) if costs else 0.0,
        "restricted_probe_total": restricted_total,
        "restricted_probe_clean": restricted_clean,
        "cross_domain_probes": probes,
        "cross_domain_denied": denied,
        "cross_domain_leaks": leaks,
        "results": per_query,
        "run_by": run_by,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    persist(deps.pool, run)
    return run


def persist(pool, run: dict[str, Any]) -> None:
    from psycopg.types.json import Jsonb

    with pool.connection() as conn:
        conn.execute(
            """INSERT INTO data.evaluation_runs
               (run_id, domain_id, corpus_version, index_version, embedding_model, answerable_total, answerable_hits,
                unanswerable_total, refusals_correct, groundedness, p95_latency_ms, avg_cost_usd,
                cross_domain_probes, cross_domain_denied, cross_domain_leaks, results, run_by)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (run["run_id"], run["domain_id"], run["corpus_version"], run["index_version"], run["embedding_model"],
             run["answerable_total"], run["answerable_hits"], run["unanswerable_total"], run["refusals_correct"],
             run["groundedness"], run["p95_latency_ms"], run["avg_cost_usd"], run["cross_domain_probes"],
             run["cross_domain_denied"], run["cross_domain_leaks"], Jsonb({"items": run["results"],
                                                                           "sources_indexed": run["sources_indexed"],
                                                                           "restricted_probe_total": run["restricted_probe_total"],
                                                                           "restricted_probe_clean": run["restricted_probe_clean"]}),
             run["run_by"]),
        )


def load_run(pool, run_id: str) -> dict[str, Any] | None:
    with pool.connection() as conn:
        row = conn.execute("SELECT * FROM data.evaluation_runs WHERE run_id = %s", (run_id,)).fetchone()
    if row is None:
        return None
    results = row.pop("results")
    row["sources_indexed"] = results.get("sources_indexed", 0)
    row["restricted_probe_total"] = results.get("restricted_probe_total", 0)
    row["restricted_probe_clean"] = results.get("restricted_probe_clean", 0)
    row["results"] = results.get("items", [])
    row["hit_rate"] = float(row["answerable_hits"]) / max(1, row["answerable_total"])
    row["refusal_accuracy"] = float(row["refusals_correct"]) / max(1, row["unanswerable_total"])
    row["groundedness"] = float(row["groundedness"])
    row["p95_latency_ms"] = float(row["p95_latency_ms"])
    row["avg_cost_usd"] = float(row["avg_cost_usd"])
    row["created_at"] = row["created_at"].isoformat()
    return row
