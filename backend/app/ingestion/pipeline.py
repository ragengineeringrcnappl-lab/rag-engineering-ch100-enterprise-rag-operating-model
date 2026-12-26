"""Ingestion pipeline (one domain at a time): validate -> hash -> chunk -> embed -> upsert.

Stages (also shown as a stepper in the UI Ingestion page):
  1. validate  every document names a source registered for this domain (agents/ingestion_agent.py)
  2. chunk     LangChain RecursiveCharacterTextSplitter, ~500 characters with overlap
  3. embed     Azure text-embedding-3-large, or the offline hashing embedder
  4. upsert    documents and chunks carry domain_id, source_id and the registry's classification

Idempotent: an unchanged document (same content hash and embedding model) is skipped. A changed document
replaces its chunks in one transaction. After the run the domain's corpus version (a hash of its document
hashes) and index version are recomputed; a release must cite those versions.
"""

from __future__ import annotations

import hashlib
from typing import Any

from app.agents.ingestion_agent import validate_documents
from app.ingestion.chunking import chunk_text


class IngestionRejected(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def corpus_version_for(pool, domain_id: str) -> str:
    with pool.connection() as conn:
        rows = conn.execute(
            "SELECT content_sha256 FROM data.documents WHERE domain_id = %s ORDER BY doc_id", (domain_id,)
        ).fetchall()
    digest = hashlib.sha256("".join(r["content_sha256"] for r in rows).encode("utf-8")).hexdigest()
    return f"corpus-{digest[:12]}" if rows else "corpus-empty"


def index_version_for(corpus_version: str, embedding_model: str) -> str:
    return f"idx-{embedding_model}-{corpus_version.removeprefix('corpus-')}"


def ingest_documents(pool, embedder, *, domain_id: str, docs: list[dict[str, Any]],
                     registry: list[dict[str, Any]], embedding_model_id: str) -> dict[str, Any]:
    accepted, errors = validate_documents(docs, registry, domain_id)
    if errors:
        raise IngestionRejected(errors)

    ingested = skipped = chunks_written = 0
    for doc in accepted:
        content_hash = hashlib.sha256(doc["text"].encode("utf-8")).hexdigest()
        with pool.connection() as conn:
            existing = conn.execute(
                "SELECT content_sha256, embedding_model FROM data.documents WHERE doc_id = %s", (doc["doc_id"],)
            ).fetchone()
        if existing and existing["content_sha256"] == content_hash and existing["embedding_model"] == embedding_model_id:
            skipped += 1
            continue

        chunks = chunk_text(doc["text"])
        vectors = embedder.embed_documents(chunks)
        with pool.connection() as conn:
            with conn.transaction():
                conn.execute(
                    """INSERT INTO data.documents
                       (doc_id, domain_id, source_id, title, classification, content_sha256, embedding_model, chunk_count)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (doc_id) DO UPDATE SET
                         domain_id=EXCLUDED.domain_id, source_id=EXCLUDED.source_id, title=EXCLUDED.title,
                         classification=EXCLUDED.classification, content_sha256=EXCLUDED.content_sha256,
                         embedding_model=EXCLUDED.embedding_model, chunk_count=EXCLUDED.chunk_count,
                         ingested_at=now()""",
                    (doc["doc_id"], domain_id, doc["source_id"], doc["title"], doc["classification"],
                     content_hash, embedding_model_id, len(chunks)),
                )
                conn.execute("DELETE FROM data.chunks WHERE doc_id = %s", (doc["doc_id"],))
                for position, (content, vector) in enumerate(zip(chunks, vectors)):
                    conn.execute(
                        """INSERT INTO data.chunks
                           (doc_id, chunk_index, domain_id, source_id, classification, title, content,
                            embedding, embedding_model)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)""",
                        (doc["doc_id"], position, domain_id, doc["source_id"], doc["classification"],
                         doc["title"], content,
                         "[" + ",".join(f"{v:.8f}" for v in vector) + "]", embedding_model_id),
                    )
        ingested += 1
        chunks_written += len(chunks)

    corpus = corpus_version_for(pool, domain_id)
    return {
        "domain_id": domain_id,
        "documents_seen": len(docs),
        "documents_ingested": ingested,
        "documents_skipped": skipped,
        "chunks_written": chunks_written,
        "corpus_version": corpus,
        "index_version": index_version_for(corpus, embedding_model_id),
        "embedding_model": embedding_model_id,
    }
