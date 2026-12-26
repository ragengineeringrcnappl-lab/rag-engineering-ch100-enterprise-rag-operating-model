"""Generation node (data plane). Passages are fitted into the decision's input budget, then the
answerer writes a cited answer. With no passage above the retrieval score floor the service refuses,
so an out-of-scope question never receives a guessed answer.
"""

from __future__ import annotations

from app.llm.budget import approx_tokens, estimate_cost, fit_context

REFUSAL = "I cannot find this in the sources you can access for this product."


async def run(state: dict, deps) -> dict:
    decision = state["decision"].decision
    passages = state.get("passages", [])
    if not passages:
        return {"answer": None, "refused": True, "model_id": None, "passages": [], "citations": [],
                "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    fitted = fit_context(passages, decision.max_input_tokens)
    text = await deps.answerer.answer(state["question"], fitted, decision.max_output_tokens)
    if not text:
        return {"answer": None, "refused": True, "model_id": deps.answerer.model_id, "passages": fitted,
                "citations": [], "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    input_tokens = sum(approx_tokens(p["content"]) for p in fitted) + approx_tokens(state["question"])
    output_tokens = approx_tokens(text)
    cost = estimate_cost(input_tokens, output_tokens, deps.settings.price_input_per_1k, deps.settings.price_output_per_1k)
    cost += estimate_cost(approx_tokens(state["question"]), 0, deps.settings.price_embedding_per_1k, 0)
    citations = [
        {"doc_id": p["doc_id"], "source_id": p["source_id"], "title": p["title"],
         "classification": p["classification"], "chunk_index": p["chunk_index"], "score": p["score"]}
        for p in fitted
    ]
    return {"answer": text, "refused": False, "model_id": deps.answerer.model_id, "passages": fitted,
            "citations": citations, "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cost_usd": round(cost, 6)}
