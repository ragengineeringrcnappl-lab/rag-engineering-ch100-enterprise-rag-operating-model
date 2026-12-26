"""SLO reporting (PRD section 9). Measured against the targets of the domain's service tier.

Availability is measured as the share of queries that did not end in an upstream error, latency as
p95 of query latency, groundedness as the mean of answer groundedness, freshness as the share of
sources updated within their refresh SLO, and accountability as the share of sources with a named owner.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

ERROR_REASONS = {"UPSTREAM_ERROR"}


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(0.95 * len(ordered)))
    return float(ordered[rank - 1])


def freshness_status(last_updated: date, refresh_slo_days: int, today: date) -> str:
    return "fresh" if (today - last_updated).days <= refresh_slo_days else "stale"


def _row(name: str, measured: float | None, target: float, higher_is_better: bool, unit: str) -> dict[str, Any]:
    if measured is None:
        return {"slo": name, "measured": None, "target": target, "unit": unit, "attained": False, "note": "no data yet"}
    attained = measured >= target if higher_is_better else measured <= target
    return {"slo": name, "measured": round(measured, 2), "target": target, "unit": unit, "attained": attained}


def slo_report(*, tier_targets: dict[str, Any], query_rows: list[dict[str, Any]],
               sources: list[dict[str, Any]], today: date) -> dict[str, Any]:
    total = len(query_rows)
    success = sum(1 for r in query_rows if r["reason_code"] not in ERROR_REASONS)
    latencies = [float(r["latency_ms"]) for r in query_rows]
    grounded = [float(r["groundedness"]) for r in query_rows if r.get("groundedness") is not None]

    freshness = [freshness_status(s["last_updated"], s["refresh_slo_days"], today) for s in sources]
    fresh_pct = 100.0 * freshness.count("fresh") / len(freshness) if freshness else None
    owned_pct = 100.0 * sum(1 for s in sources if s.get("authoritative_owner")) / len(sources) if sources else None

    rows = [
        _row("availability", 100.0 * success / total if total else None, tier_targets["availability_pct"], True, "%"),
        _row("p95 latency", p95(latencies) if total else None, tier_targets["p95_latency_ms"], False, "ms"),
        _row("groundedness", (sum(grounded) / len(grounded)) if grounded else None, tier_targets["groundedness_min"], True, "score"),
        _row("source freshness", fresh_pct, tier_targets["source_freshness_pct"], True, "%"),
        _row("source accountability", owned_pct, 100.0, True, "%"),
    ]
    attained = sum(1 for r in rows if r["attained"])
    return {
        "queries": total,
        "slos": rows,
        "attained": attained,
        "total": len(rows),
        "attainment_pct": round(100.0 * attained / len(rows), 1),
        "stale_sources": [s["source_id"] for s, f in zip(sources, freshness) if f == "stale"],
    }
