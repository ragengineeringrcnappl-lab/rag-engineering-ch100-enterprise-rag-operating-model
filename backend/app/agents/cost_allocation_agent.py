"""Cost allocation per domain (PRD section 5, item 8, and section 10 acceptance).

Direct cost of a domain = its query cost (inference and embeddings) plus storage for its chunks.
The shared platform pool is allocated by each domain's share of queries; if nobody queried, the pool is
split equally. Money is handled in integer cents and the rounding remainder goes to the largest domain,
so allocations always add up exactly to the total.
"""

from __future__ import annotations

from typing import Any


def _cents(amount: float) -> int:
    return int(round(float(amount) * 100))


def storage_cost(chunks: int, rate_per_1k_chunks_month: float) -> float:
    return chunks / 1000 * rate_per_1k_chunks_month


def allocate(domains: list[dict[str, Any]], shared_pool_usd: float,
             storage_rate_per_1k_chunks_month: float) -> dict[str, Any]:
    """Each domain dict: domain_id, cost_centre, monthly_budget_usd, queries, query_cost_usd, chunks."""
    if not domains:
        return {"rows": [], "direct_usd": 0.0, "shared_usd": 0.0, "total_usd": 0.0, "reconciles": True}

    shared_cents = _cents(shared_pool_usd)
    total_queries = sum(d["queries"] for d in domains)
    weights = [d["queries"] for d in domains] if total_queries else [1] * len(domains)
    weight_sum = sum(weights)

    shares = [shared_cents * w // weight_sum for w in weights]
    remainder = shared_cents - sum(shares)
    largest = max(range(len(domains)), key=lambda i: (weights[i], -i))
    shares[largest] += remainder

    rows = []
    for d, share in zip(domains, shares):
        direct = _cents(d["query_cost_usd"]) + _cents(storage_cost(d["chunks"], storage_rate_per_1k_chunks_month))
        total = direct + share
        budget = _cents(d["monthly_budget_usd"])
        rows.append({
            "domain_id": d["domain_id"],
            "cost_centre": d["cost_centre"],
            "queries": d["queries"],
            "direct_usd": direct / 100,
            "shared_usd": share / 100,
            "total_usd": total / 100,
            "budget_usd": budget / 100,
            "budget_used_pct": round(100.0 * total / budget, 1) if budget else 0.0,
        })
    direct_total = sum(_cents(r["direct_usd"]) for r in rows)
    total_cents = sum(_cents(r["total_usd"]) for r in rows)
    return {
        "rows": rows,
        "direct_usd": direct_total / 100,
        "shared_usd": shared_cents / 100,
        "total_usd": total_cents / 100,
        "reconciles": total_cents == direct_total + shared_cents,
    }
