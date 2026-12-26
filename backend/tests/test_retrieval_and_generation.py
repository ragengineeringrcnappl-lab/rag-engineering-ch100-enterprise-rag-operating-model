"""Chunking and embeddings (LangChain), the lexical gate, groundedness, and the query graph's routing."""

from app.agents.citation_verifier_agent import groundedness
from app.agents.retrieval_agent import cache_key, content_terms, lexical_gate
from app.ingestion.chunking import CHUNK_SIZE, chunk_text
from app.llm.budget import approx_tokens, fit_context, truncate_to_tokens
from app.llm.embeddings import HashingEmbeddings
from app.workflows.query_graph import _after_retrieve, _continue_if_allowed

from tests.helpers import decision

PASSAGES = [
    {"content": "Returns without a receipt become a store credit at the lowest price paid in the last 90 days."},
    {"content": "Fire exits must be cleared before the next customer enters the aisle."},
]


def test_chunks_respect_the_size_and_drop_blank_chunks():
    text = ("Paragraph about returns. " * 80 + "\n\n") + ("Paragraph about safety. " * 80)
    chunks = chunk_text(text)
    assert len(chunks) > 1
    assert all(len(c) <= CHUNK_SIZE for c in chunks)
    assert all(c.strip() for c in chunks)


def test_hashing_embeddings_are_normalised_deterministic_and_lexical():
    emb = HashingEmbeddings(1536)
    a = emb.embed_query("blocked fire exit")
    assert len(a) == 1536
    assert abs(sum(x * x for x in a) - 1.0) < 1e-6
    assert a == emb.embed_query("blocked fire exit")
    related = sum(x * y for x, y in zip(a, emb.embed_documents(["a blocked fire exit in aisle four"])[0]))
    unrelated = sum(x * y for x, y in zip(a, emb.embed_documents(["quarterly pay band ranges"])[0]))
    assert related > unrelated


def test_lexical_gate_keeps_only_passages_that_share_a_content_word():
    kept = lexical_gate("What is the chief executive's home address?", PASSAGES)
    assert kept == []
    kept = lexical_gate("How is a return without a receipt handled?", PASSAGES)
    assert [p["content"][:7] for p in kept] == ["Returns"]


def test_stopwords_do_not_count_as_content():
    assert content_terms("What is the and for?") == set()


def test_groundedness_is_full_when_each_claim_is_in_its_cited_passage():
    answer = "Returns without a receipt become a store credit at the lowest price paid. [1] Fire exits must be cleared. [2]"
    assert groundedness(answer, PASSAGES) == 1.0


def test_groundedness_drops_when_a_claim_cites_the_wrong_passage():
    answer = "Fire exits must be cleared before the next customer enters. [1]"
    assert groundedness(answer, PASSAGES) == 0.0


def test_refusal_has_no_groundedness_and_missing_citations_score_zero():
    assert groundedness(None, PASSAGES) is None
    assert groundedness("A claim with no citation at all.", PASSAGES) == 0.0


def test_cache_key_changes_with_classification_model_or_index():
    base = cache_key("store_ops", "Q?", decision())
    assert cache_key("store_ops", "q?", decision()) == base
    assert cache_key("store_ops", "Q?", decision(allowed_classifications=["public"])) != base
    assert cache_key("store_ops", "Q?", decision(index_version="idx-b")) != base


def test_budget_helpers_truncate_and_fit():
    assert approx_tokens("one two three") >= 3
    assert len(truncate_to_tokens("a b c d e f g h", 4).split()) <= 4
    fitted = fit_context([{"content": "word " * 500}, {"content": "tail"}], 100)
    assert len(fitted) == 1 and approx_tokens(fitted[0]["content"]) <= 100


def test_denied_request_short_circuits_to_audit():
    route = _continue_if_allowed("policy")
    assert route({"allowed": True}) == "policy"
    assert route({"allowed": False}) == "audit"


def test_cache_hit_skips_generation_and_miss_generates():
    assert _after_retrieve({"allowed": True, "cache_hit": True}) == "audit"
    assert _after_retrieve({"allowed": True, "cache_hit": False}) == "generate"
    assert _after_retrieve({"allowed": False}) == "audit"
