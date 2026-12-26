"""LangGraph workflow for one domain query:

    identity -> policy -> enforce -> retrieve -> generate -> verify -> audit

Any step that sets allowed=False short-circuits to audit, so every request, allowed or denied, leaves
an evidence row. A cache hit skips generation. Each node delegates to one agent module in app/agents/.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents import (
    audit_agent,
    citation_verifier_agent,
    enforcement_agent,
    generation_agent,
    identity_agent,
    policy_agent,
    retrieval_agent,
)
from app.runtime import Deps


class QueryState(TypedDict, total=False):
    request_id: str
    token: str
    domain_id: str
    question: str
    classification: str
    top_k: int
    started: float
    claims: dict[str, Any]
    decision: Any
    allowed: bool | None
    reason_code: str
    error: str
    policy_version: str | None
    passages: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    answer: str | None
    refused: bool
    model_id: str | None
    cache_hit: bool
    cache_key: str | None
    groundedness: float | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    audited: bool
    latency_ms: float


def initial_state(*, token: str, domain_id: str, question: str, classification: str, top_k: int) -> QueryState:
    return {
        "request_id": str(uuid.uuid4()), "token": token, "domain_id": domain_id, "question": question,
        "classification": classification, "top_k": top_k, "started": time.perf_counter(),
        "allowed": None, "reason_code": "", "passages": [], "citations": [], "refused": False,
        "cache_hit": False, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
    }


def _continue_if_allowed(next_node: str):
    def route(state: QueryState) -> str:
        return next_node if state.get("allowed") else "audit"

    return route


def _after_retrieve(state: QueryState) -> str:
    if not state.get("allowed"):
        return "audit"
    return "audit" if state.get("cache_hit") else "generate"


def build_query_graph(deps: Deps):
    async def identity(state: QueryState) -> dict:
        return await identity_agent.run(state, deps)

    async def policy(state: QueryState) -> dict:
        return await policy_agent.run(state, deps)

    async def enforce(state: QueryState) -> dict:
        return await enforcement_agent.run(state, deps)

    async def retrieve(state: QueryState) -> dict:
        return await retrieval_agent.run(state, deps)

    async def generate(state: QueryState) -> dict:
        return await generation_agent.run(state, deps)

    async def verify(state: QueryState) -> dict:
        return await citation_verifier_agent.run(state, deps)

    async def audit(state: QueryState) -> dict:
        return await audit_agent.run(state, deps)

    graph = StateGraph(QueryState)
    graph.add_node("identity", identity)
    graph.add_node("policy", policy)
    graph.add_node("enforce", enforce)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_node("verify", verify)
    graph.add_node("audit", audit)

    graph.set_entry_point("identity")
    graph.add_conditional_edges("identity", _continue_if_allowed("policy"))
    graph.add_conditional_edges("policy", _continue_if_allowed("enforce"))
    graph.add_conditional_edges("enforce", _continue_if_allowed("retrieve"))
    graph.add_conditional_edges("retrieve", _after_retrieve)
    graph.add_conditional_edges("generate", _continue_if_allowed("verify"))
    graph.add_edge("verify", "audit")
    graph.add_edge("audit", END)
    return graph.compile()


async def execute_query(graph, *, token: str, domain_id: str, question: str, classification: str = "public",
                        top_k: int = 4) -> dict[str, Any]:
    """Runs the whole workflow once and returns the final state. Used by the API and the evaluation harness."""
    return await graph.ainvoke(initial_state(token=token, domain_id=domain_id, question=question,
                                             classification=classification, top_k=top_k))
