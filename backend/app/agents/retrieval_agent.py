"""Retrieval node (data plane). One similarity search over pgvector with three mandatory filters:
domain_id (the product), the classifications the decision allows, and the embedding model the domain
was indexed with. The filter is in the SQL, so a missing filter cannot leak rows from another domain.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import re

from app.llm.answerer import STOPWORDS
from app.models import PolicyDecision

_WORD = re.compile(r"[a-z0-9]+")


def content_terms(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if len(w) > 2 and w not in STOPWORDS}


def lexical_gate(question: str, passages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Offline (hashing) embeddings measure shared tokens, so an unrelated question still scores 0.1 to 0.2.
    Such a passage must also share a content word with the question. Semantic embeddings skip this gate."""
    terms = content_terms(question)
    return [p for p in passages if terms & content_terms(p["content"])]


def cache_key(domain_id: str, question: str, decision: PolicyDecision) -> str:
    raw = json.dumps(
        [domain_id, question.strip().lower(), sorted(decision.allowed_classifications),
         decision.embedding_model, decision.index_version],
        sort_keys=True,
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def search(pool, *, domain_id: str, classifications: list[str], model: str, vector: list[float],
           top_k: int, min_score: float) -> list[dict[str, Any]]:
    literal = "[" + ",".join(f"{v:.8f}" for v in vector) + "]"
    with pool.connection() as conn:
        rows = conn.execute(
            """SELECT doc_id, source_id, title, classification, chunk_index, content,
                      1 - (embedding <=> %s::vector) AS score
               FROM data.chunks
               WHERE domain_id = %s
                 AND classification = ANY(%s)
                 AND embedding_model = %s
               ORDER BY embedding <=> %s::vector
               LIMIT %s""",
            (literal, domain_id, classifications, model, literal, top_k),
        ).fetchall()
    return [
        {**row, "score": round(float(row["score"]), 4)}
        for row in rows
        if float(row["score"]) >= min_score
    ]


async def run(state: dict, deps) -> dict:
    decision = state["decision"].decision
    key = cache_key(state["domain_id"], state["question"], decision)
    if deps.flags.get("answer_cache_enabled"):
        with deps.pool.connection() as conn:
            hit = conn.execute("SELECT answer FROM data.answer_cache WHERE cache_key = %s", (key,)).fetchone()
        if hit:
            cached = hit["answer"]
            return {"cache_hit": True, "answer": cached["answer"], "citations": cached["citations"],
                    "passages": [], "groundedness": cached["groundedness"], "cache_key": key}
    vector = deps.embedder.embed_query(state["question"])
    passages = search(
        deps.pool, domain_id=state["domain_id"], classifications=decision.allowed_classifications,
        model=decision.embedding_model, vector=vector, top_k=state["top_k"],
        min_score=deps.settings.min_retrieval_score,
    )
    if decision.embedding_model.startswith("local-hash"):
        passages = lexical_gate(state["question"], passages)
    return {"cache_hit": False, "passages": passages, "cache_key": key}
