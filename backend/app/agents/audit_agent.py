"""Audit node (data plane). Every request, allowed or denied, leaves one audit row and one query-log row.
The audit row stores a hash of the question, never the text. The query-log row feeds SLO and cost reports.
"""

from __future__ import annotations

import time

from app.models import PolicyDecision


def query_log_row(state: dict) -> dict:
    decision: PolicyDecision | None = state["decision"].decision if state.get("decision") else None
    latency = (time.perf_counter() - state["started"]) * 1000 if state.get("started") else 0.0
    return {
        "request_id": state["request_id"],
        "domain_id": state["domain_id"],
        "subject_id": (state.get("claims") or {}).get("sub"),
        "allowed": bool(state.get("allowed")),
        "reason_code": state.get("reason_code") or "UNKNOWN",
        "latency_ms": round(latency, 2),
        "input_tokens": int(state.get("input_tokens") or 0),
        "output_tokens": int(state.get("output_tokens") or 0),
        "cost_usd": float(state.get("cost_usd") or 0.0),
        "groundedness": state.get("groundedness"),
        "cache_hit": bool(state.get("cache_hit")),
        "policy_version": decision.policy_version if decision else None,
    }


async def run(state: dict, deps) -> dict:
    data = query_log_row(state)
    deps.audit.record(
        request_id=data["request_id"],
        service_identity="data-plane",
        domain_id=data["domain_id"],
        subject_id=data["subject_id"],
        action="query",
        resource=f"domain:{data['domain_id']}",
        decision="allow" if data["allowed"] else "deny",
        reason_code=data["reason_code"],
        policy_version=data["policy_version"],
        question=state.get("question"),
        detail={"cache_hit": data["cache_hit"], "cost_usd": data["cost_usd"]},
    )
    deps.query_log.insert(data)
    return {"audited": True, "latency_ms": data["latency_ms"]}
