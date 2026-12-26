"""Data plane API: the domain query gateway, ingestion, evaluation runs and internal service endpoints.
Every query is checked against a signed control-plane decision before retrieval starts.

Run: uvicorn app.data_plane.api:app --port 8000
Docs: http://localhost:8000/docs  (Swagger)   http://localhost:8000/redoc
"""

from __future__ import annotations

import hmac
import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import evaluation_agent
from app.audit.store import AuditStore
from app.config import load_settings
from app.data_plane.control_plane_client import ControlPlaneClient, ControlPlaneUnavailable
from app.data_plane.query_log import QueryLog
from app.evalsets import EVAL_BOTS, load_eval_sets
from app.feature_flags import load_flags
from app.ingestion.pipeline import IngestionRejected, ingest_documents
from app.llm.answerer import build_answerer
from app.llm.embeddings import build_embedder
from app.models import DocumentUpload, EvaluationReport, IngestReport, QueryRequest, QueryResponse
from app.runtime import Deps
from app.security.tokens import TokenError, verify_token
from app.workflows.query_graph import build_query_graph, execute_query

TAGS = [
    {"name": "query", "description": "Permission-filtered, domain-scoped question answering with citations."},
    {"name": "ingestion", "description": "Per-domain ingestion: validate against the source registry, chunk, embed, upsert."},
    {"name": "documents", "description": "Document metadata for a domain. No chunk text is returned here."},
    {"name": "evaluation", "description": "Domain evaluation runs: hit rate, refusal accuracy, groundedness, cross-domain probes."},
    {"name": "internal", "description": "Service-to-service endpoints for the control plane. Not for end users."},
    {"name": "status", "description": "Flags, serving model and control-plane reachability."},
    {"name": "health", "description": "Liveness."},
]

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    flags = load_flags()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=10, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    control = ControlPlaneClient(settings.control_plane_url, settings.service_secret,
                                 settings.control_plane_timeout_seconds)
    deps = Deps(
        settings=settings,
        flags=flags,
        pool=pool,
        control_plane=control,
        embedder=build_embedder(settings, flags),
        answerer=build_answerer(flags),
        audit=AuditStore(pool),
        query_log=QueryLog(pool),
    )
    app.state.deps = deps
    app.state.graph = build_query_graph(deps)
    yield
    await control.close()
    pool.close()


app = FastAPI(
    title="Retail Knowledge Operating Model — Data Plane",
    version="1.0.0",
    summary="Domain query gateway, ingestion, evaluation runs and internal service endpoints (Chapter 100).",
    description=(
        "Serves three retail knowledge products (store operations, supply chain, HR) from one platform. "
        "A query runs only when the control plane has issued a signed decision for that domain. "
        "Cross-domain, retired, suspended and drifted requests are refused before any index is searched."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


# ----- auth helpers ----------------------------------------------------------
def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    return authorization[len("Bearer "):]


def current_claims(request: Request, authorization: str | None = Header(default=None)) -> dict:
    try:
        return verify_token(_bearer(authorization), request.app.state.deps.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def require_any(claims: dict, roles: list[str]) -> None:
    if not any(r in claims.get("roles", []) for r in roles):
        raise HTTPException(status_code=403, detail=f"one of {roles} is required")


def require_service(request: Request, x_service_identity: str | None = Header(default=None),
                    x_service_key: str | None = Header(default=None)) -> None:
    settings = request.app.state.deps.settings
    if x_service_identity != "control-plane" or not x_service_key or not hmac.compare_digest(
        x_service_key, settings.service_secret
    ):
        raise HTTPException(status_code=401, detail="service credentials rejected")


def _iso(rows: list[dict], *keys: str) -> list[dict]:
    for row in rows:
        for key in keys:
            if row.get(key) is not None and hasattr(row[key], "isoformat"):
                row[key] = row[key].isoformat()
    return rows


def _check_domain(domain_id: str) -> None:
    """Shape check only. Existence is decided by the control plane's registry (404 or DOMAIN_NOT_FOUND)."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", domain_id):
        raise HTTPException(status_code=404, detail=f"invalid domain id '{domain_id}'")


# ----- health and status -------------------------------------------------------
@app.get("/health", tags=["health"], summary="Liveness")
def health() -> dict:
    return {"status": "ok", "service": "data-plane"}


@app.get("/v1/status", tags=["status"], summary="Flags, serving embedding model and control-plane reachability")
async def status(request: Request) -> dict:
    deps: Deps = request.app.state.deps
    reachable = await deps.control_plane.health()
    return {
        "service": "data-plane",
        "control_plane_reachable": reachable,
        "mode": "normal" if reachable else "fail-closed (no decisions possible)",
        "embedding_model": deps.settings.embedding_model_id,
        "answerer": deps.answerer.model_id,
        "flags": deps.flags,
        "eval_bots": sorted(EVAL_BOTS),
    }


# ----- query -----------------------------------------------------------------------
@app.post(
    "/v1/domains/{domain_id}/query",
    tags=["query"],
    response_model=QueryResponse,
    summary="Ask a question of one domain product",
    responses={
        200: {"description": "Allowed. The answer and citations come from this domain only."},
        401: {"description": "Missing, invalid or expired user token, or the decision service is unreachable"},
        403: {"description": "Denied: cross-domain, not entitled, retired, suspended, revoked, classification, or drift. reason_code says which."},
        404: {"description": "Unknown domain"},
    },
)
async def query(domain_id: str, body: QueryRequest, request: Request,
                authorization: str | None = Header(default=None)) -> JSONResponse:
    """Runs the LangGraph workflow: identity, policy, enforcement, retrieval, generation, verification, audit.

    The control plane decides; this service enforces. Retrieval is filtered by domain_id, by the
    classifications in the decision, and by the embedding model the domain was indexed with.
    """
    _check_domain(domain_id)
    started = time.perf_counter()
    state = await execute_query(
        request.app.state.graph,
        token=_bearer(authorization), domain_id=domain_id, question=body.question,
        classification=body.classification, top_k=body.top_k,
    )
    if state.get("reason_code") == "UNAUTHENTICATED":
        raise HTTPException(status_code=401, detail=state.get("error", "unauthenticated"))
    if state.get("reason_code") == "CONTROL_PLANE_UNAVAILABLE":
        raise HTTPException(status_code=503, detail="control plane unavailable: request refused (fail closed)")

    envelope = state.get("decision")
    decision = envelope.decision if envelope is not None else None
    allowed = bool(state.get("allowed"))
    response = QueryResponse(
        request_id=state["request_id"],
        domain_id=domain_id,
        allowed=allowed,
        reason_code=state.get("reason_code") or "UNKNOWN",
        decision_id=decision.decision_id if decision else None,
        policy_version=decision.policy_version if decision else None,
        answer=state.get("answer") if allowed else None,
        refused=bool(state.get("refused")) if allowed else False,
        model_id=state.get("model_id"),
        citations=state.get("citations", []) if allowed else [],
        index_version=decision.index_version if (decision and allowed) else None,
        groundedness=state.get("groundedness") if allowed else None,
        cache_hit=bool(state.get("cache_hit")),
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
    )
    return JSONResponse(status_code=200 if allowed else 403, content=response.model_dump())


# ----- documents and ingestion ---------------------------------------------------
@app.get("/v1/domains/{domain_id}/documents", tags=["documents"], summary="Document metadata for one domain",
         responses={403: {"description": "Caller holds no reader role for this domain"}})
def documents(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> list[dict]:
    _check_domain(domain_id)
    require_any(claims, [f"reader:{domain_id}", f"data_steward:{domain_id}", "platform_owner"])
    with request.app.state.deps.pool.connection() as conn:
        rows = conn.execute(
            """SELECT doc_id, source_id, title, classification, chunk_count, embedding_model, ingested_at
               FROM data.documents WHERE domain_id = %s ORDER BY doc_id""",
            (domain_id,),
        ).fetchall()
    return _iso(rows, "ingested_at")


async def _run_ingest(request: Request, domain_id: str, docs: list[dict[str, Any]]) -> IngestReport:
    deps: Deps = request.app.state.deps
    registry = await deps.control_plane.sources(domain_id)
    try:
        report = ingest_documents(deps.pool, deps.embedder, domain_id=domain_id, docs=docs, registry=registry,
                                  embedding_model_id=deps.settings.embedding_model_id)
    except IngestionRejected as exc:
        raise HTTPException(status_code=422, detail=exc.errors) from exc
    deps.audit.record(request_id=str(uuid.uuid4()), service_identity="data-plane", domain_id=domain_id,
                      subject_id=None, action="ingest", resource=f"domain:{domain_id}", decision="allow",
                      reason_code="INGESTED", detail={"ingested": report["documents_ingested"],
                                                     "corpus_version": report["corpus_version"]})
    return IngestReport(**report)


@app.post(
    "/v1/domains/{domain_id}/ingest",
    tags=["ingestion"],
    response_model=IngestReport,
    summary="Ingest this domain's synthetic corpus file",
    responses={
        403: {"description": "Caller is not the domain's data steward or a platform owner"},
        422: {"description": "A document names an unregistered source, another domain's source, or an inactive source"},
    },
)
async def ingest(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> IngestReport:
    _check_domain(domain_id)
    require_any(claims, [f"data_steward:{domain_id}", "platform_owner"])
    raw = json.loads((Path(request.app.state.deps.settings.fixtures_dir) / "retail_corpus.json").read_text(encoding="utf-8"))
    docs = [d for d in raw["documents"] if d["domain_id"] == domain_id]
    return await _run_ingest(request, domain_id, docs)


@app.post(
    "/v1/domains/{domain_id}/documents",
    tags=["ingestion"],
    response_model=IngestReport,
    summary="Upload documents to one domain (used by the lifecycle drill)",
    responses={
        403: {"description": "Caller is not the domain's data steward or a platform owner"},
        422: {"description": "Unregistered, foreign or inactive source, or a duplicate doc_id"},
    },
)
async def upload_documents(domain_id: str, body: DocumentUpload, request: Request,
                           claims: dict = Depends(current_claims)) -> IngestReport:
    _check_domain(domain_id)
    require_any(claims, [f"data_steward:{domain_id}", "platform_owner"])
    return await _run_ingest(request, domain_id, [d.model_dump() for d in body.documents])


# ----- evaluation -------------------------------------------------------------------
@app.post(
    "/v1/domains/{domain_id}/evaluations",
    tags=["evaluation"],
    response_model=EvaluationReport,
    summary="Run the domain's evaluation set and cross-domain probes",
    responses={403: {"description": "Caller is not the evaluation lead"}},
)
async def run_evaluations(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> dict:
    _check_domain(domain_id)
    require_any(claims, ["evaluation_lead"])
    from app.agents.evaluation_agent import run_evaluation

    deps: Deps = request.app.state.deps
    eval_set = load_eval_sets(deps.settings.fixtures_dir).get(domain_id)
    if eval_set is None:
        raise HTTPException(status_code=404, detail="no evaluation set for this domain")
    run = await run_evaluation(deps=deps, graph=request.app.state.graph, domain_id=domain_id, eval_set=eval_set,
                               all_domains=EVAL_BOTS, run_by=claims["sub"])
    return {k: run[k] for k in EvaluationReport.model_fields}


@app.get("/v1/evaluations/{run_id}", tags=["evaluation"], summary="One evaluation run with per-question results",
         responses={403: {"description": "Caller is not the evaluation lead"}, 404: {"description": "Unknown run"}})
def get_evaluation(run_id: str, request: Request, claims: dict = Depends(current_claims)) -> dict:
    require_any(claims, ["evaluation_lead", "platform_owner"])
    row = evaluation_agent.load_run(request.app.state.deps.pool, run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown evaluation run")
    return row


# ----- internal (control plane only) -------------------------------------------------
@app.get("/internal/evaluations/{run_id}", tags=["internal"], summary="Evaluation run for release gates",
         include_in_schema=True, responses={401: {"description": "Service credentials rejected"}})
def internal_evaluation(run_id: str, request: Request, _svc: None = Depends(require_service)) -> dict:
    row = evaluation_agent.load_run(request.app.state.deps.pool, run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown evaluation run")
    return row


@app.get("/internal/domains/{domain_id}/query-log", tags=["internal"], summary="Query log rows for SLO reporting",
         responses={401: {"description": "Service credentials rejected"}})
def internal_query_log(domain_id: str, request: Request, _svc: None = Depends(require_service)) -> list[dict]:
    rows = request.app.state.deps.query_log.rows(domain_id)
    return _iso(rows, "created_at")


@app.get("/internal/metrics/domains", tags=["internal"], summary="Per-domain query volume, cost and chunk counts",
         responses={401: {"description": "Service credentials rejected"}})
def internal_metrics(request: Request, _svc: None = Depends(require_service)) -> dict:
    deps: Deps = request.app.state.deps
    with deps.pool.connection() as conn:
        chunks = {r["domain_id"]: int(r["n"]) for r in conn.execute(
            "SELECT domain_id, count(*) AS n FROM data.chunks GROUP BY domain_id").fetchall()}
        docs = {r["domain_id"]: int(r["n"]) for r in conn.execute(
            "SELECT domain_id, count(*) AS n FROM data.documents GROUP BY domain_id").fetchall()}
    usage = deps.query_log.aggregate_all()
    out = {}
    for d in sorted(set(chunks) | set(docs) | set(usage)):
        u = usage.get(d, {"queries": 0, "query_cost_usd": 0.0})
        out[d] = {"queries": u["queries"], "query_cost_usd": u["query_cost_usd"],
                  "chunks": chunks.get(d, 0), "documents": docs.get(d, 0)}
    return out


@app.get("/internal/domains/{domain_id}/export", tags=["internal"],
         summary="Records to export before retirement (document manifest, query aggregate, evaluation runs)",
         responses={401: {"description": "Service credentials rejected"}})
def internal_export(domain_id: str, request: Request, _svc: None = Depends(require_service)) -> dict:
    _check_domain(domain_id)
    deps: Deps = request.app.state.deps
    with deps.pool.connection() as conn:
        manifest = conn.execute(
            """SELECT doc_id, source_id, title, classification, content_sha256, chunk_count, embedding_model
               FROM data.documents WHERE domain_id = %s ORDER BY doc_id""", (domain_id,)).fetchall()
        runs = conn.execute(
            """SELECT run_id, corpus_version, index_version, embedding_model, created_at
               FROM data.evaluation_runs WHERE domain_id = %s ORDER BY created_at""", (domain_id,)).fetchall()
    log = deps.query_log.rows(domain_id)
    aggregate = {
        "queries": len(log),
        "allowed": sum(1 for r in log if r["allowed"]),
        "denied": sum(1 for r in log if not r["allowed"]),
        "reason_counts": {k: sum(1 for r in log if r["reason_code"] == k) for k in {r["reason_code"] for r in log}},
        "cost_usd": round(sum(float(r["cost_usd"]) for r in log), 6),
    }
    return {"document_manifest": _iso(manifest), "query_aggregate": aggregate, "evaluation_runs": _iso(runs, "created_at")}


@app.post("/internal/domains/{domain_id}/purge", tags=["internal"],
          summary="Delete chunks, documents, answer cache and query log; return counts before and after",
          responses={401: {"description": "Service credentials rejected"}})
def internal_purge(domain_id: str, request: Request, _svc: None = Depends(require_service)) -> dict:
    _check_domain(domain_id)
    deps: Deps = request.app.state.deps
    tables = {
        "documents": "data.documents",
        "chunks": "data.chunks",
        "answer_cache": "data.answer_cache",
        "query_log": "data.query_log",
    }

    def counts() -> dict[str, int]:
        with deps.pool.connection() as conn:
            return {k: int(conn.execute(f"SELECT count(*) AS n FROM {t} WHERE domain_id = %s",
                                        (domain_id,)).fetchone()["n"]) for k, t in tables.items()}

    before = counts()
    with deps.pool.connection() as conn:
        with conn.transaction():
            conn.execute("DELETE FROM data.answer_cache WHERE domain_id = %s", (domain_id,))
            conn.execute("DELETE FROM data.query_log WHERE domain_id = %s", (domain_id,))
            conn.execute("DELETE FROM data.documents WHERE domain_id = %s", (domain_id,))  # cascades to chunks
    after = counts()
    return {"domain_id": domain_id, "before": before, "after": after}
