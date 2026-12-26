"""Control plane API: identity, the platform service catalogue, domain registration and lifecycle, sources,
grants, release gates and approvals, policy decisions, SLO and cost reporting, incidents, retirement, and
audit reads. It never retrieves documents itself.

Run: uvicorn app.control_plane.api:app --port 8001
Docs: http://localhost:8001/docs  (Swagger)   http://localhost:8001/redoc
"""

from __future__ import annotations

import hmac
import json
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import (
    cost_allocation_agent,
    lifecycle_agent,
    onboarding_agent,
    raci_agent,
    release_gate_agent,
    retirement_agent,
    slo_agent,
)
from app.agents.catalogue_agent import catalogue
from app.agents.incident_agent import route_incident
from app.agents.policy_agent import evaluate_access
from app.agents.registration_agent import ALLOWED_MODELS, validate_registration
from app.agents.service_tier_agent import SERVICE_TIERS, assign_tier, tier_targets
from app.agents.source_steward_agent import validate_source, with_freshness
from app.audit.store import AuditStore
from app.config import load_settings
from app.control_plane.data_client import DataPlaneClient, DataPlaneError
from app.control_plane.identity_store import load_identities
from app.control_plane.store import ControlStore
from app.feature_flags import load_flags
from app.models import (
    ApprovalCreate,
    DecisionRequest,
    DomainCreate,
    GrantCreate,
    IncidentCreate,
    LifecycleChange,
    LoginRequest,
    ModelChange,
    RejectCreate,
    ReleaseCreate,
    RetirementRequest,
    SignedDecision,
    SourceCreate,
    TokenResponse,
)
from app.security.envelope import sign_decision
from app.security.tokens import TokenError, issue_token, verify_token

SERVICE_IDENTITY = "data-plane"
TOKEN_TTL_SECONDS = 3600
RETIREMENT_FROM = lifecycle_agent.RETIREMENT_FROM

TAGS = [
    {"name": "auth", "description": "Synthetic demo login. Replace with Microsoft Entra ID (OIDC) in production."},
    {"name": "catalogue", "description": "Platform service catalogue, RACI, service tiers and lifecycle states (public)."},
    {"name": "domains", "description": "Domain products: registration, fit assessment, lifecycle, model change and onboarding plan."},
    {"name": "sources", "description": "Source registration with owner, classification, freshness, retention and deletion contract."},
    {"name": "grants", "description": "Access grants per subject and domain. Revocation takes effect at the next decision."},
    {"name": "releases", "description": "Release gates (seven), evidence and the RACI approval record."},
    {"name": "decisions", "description": "Policy decisions for the data plane, signed by the control plane."},
    {"name": "reporting", "description": "SLO attainment and cost allocation per domain, with shared platform cost explained."},
    {"name": "incidents", "description": "Incident routing to the accountable owner, with an escalation path."},
    {"name": "retirement", "description": "Retirement: approvals, export, access revocation, index and cache deletion, evidence."},
    {"name": "audit", "description": "Read-only access to the append-only audit trail."},
    {"name": "internal", "description": "Service-to-service endpoints for the data plane. Not for end users."},
    {"name": "health", "description": "Liveness and database check."},
]


def _load_shared_costs(fixtures_dir: str) -> list[dict[str, Any]]:
    raw = json.loads((Path(fixtures_dir) / "domains.json").read_text(encoding="utf-8"))
    return raw["shared_platform_costs"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=10, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    app.state.settings = settings
    app.state.flags = load_flags()
    app.state.pool = pool
    app.state.store = ControlStore(pool)
    app.state.audit = AuditStore(pool)
    app.state.identities = load_identities(f"{settings.fixtures_dir}/identities.json")
    app.state.data = DataPlaneClient(settings.data_plane_url, settings.service_secret)
    app.state.store.seed_shared_costs(_load_shared_costs(settings.fixtures_dir))
    yield
    app.state.data.close()
    pool.close()


app = FastAPI(
    title="Retail Knowledge Operating Model — Control Plane",
    version="1.0.0",
    summary="Service catalogue, domain lifecycle, release gates, RACI, SLOs, cost allocation and retirement (Chapter 100).",
    description=(
        "The platform's governance service. It registers domain products, decides and signs access, runs "
        "the release gates and records RACI approvals, reports SLOs and cost, and retires products with "
        "deletion evidence. Domain query traffic goes to the data plane."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


# ----- helpers ----------------------------------------------------------------
def current_claims(request: Request, authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    try:
        return verify_token(authorization[len("Bearer "):], request.app.state.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def require_any(claims: dict, roles: list[str]) -> None:
    if not any(r in claims.get("roles", []) for r in roles):
        raise HTTPException(status_code=403, detail=f"one of {roles} is required")


def require_service(request: Request, x_service_identity: str | None = Header(default=None),
                    x_service_key: str | None = Header(default=None)) -> None:
    settings = request.app.state.settings
    if x_service_identity != SERVICE_IDENTITY or not x_service_key or not hmac.compare_digest(
        x_service_key, settings.service_secret
    ):
        raise HTTPException(status_code=401, detail="service credentials rejected")


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


def _domain_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "domain_id": row["domain_id"], "name": row["name"], "business_owner": row["business_owner"],
        "technical_owner": row["technical_owner"], "data_steward": row["data_steward"],
        "risk_tier": row["risk_tier"], "service_tier": row["service_tier"],
        "lifecycle_state": row["lifecycle_state"], "cost_centre": row["cost_centre"],
        "monthly_budget_usd": float(row["monthly_budget_usd"]), "cohort_size": row["cohort_size"],
        "embedding_model": row["embedding_model"], "released_embedding_model": row.get("released_embedding_model"),
        "corpus_version": row["corpus_version"], "index_version": row["index_version"],
        "on_call_owner": row.get("on_call_owner"), "dashboards_url": row.get("dashboards_url"),
        "rollback_plan": row.get("rollback_plan"), "eval_thresholds": row.get("eval_thresholds") or {},
        "created_at": _iso(row["created_at"]), "launched_at": _iso(row.get("launched_at")),
        "retired_at": _iso(row.get("retired_at")),
    }


def _get_domain(request: Request, domain_id: str) -> dict[str, Any]:
    row = request.app.state.store.get_domain(domain_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown domain '{domain_id}'")
    return row


def _audit(request: Request, **kwargs: Any) -> None:
    request.app.state.audit.record(service_identity="control-plane", **kwargs)


def _release_out(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "release_id": row["release_id"], "domain_id": row["domain_id"], "product_version": row["product_version"],
        "corpus_version": row["corpus_version"], "index_version": row["index_version"],
        "evaluation_run_id": row["evaluation_run_id"], "status": row["status"],
        "submitted_by": row["submitted_by"], "gate_results": row["gate_results"],
        "required_approvals": row["required_approvals"], "approvals": row["approvals"],
        "evidence": row["evidence"], "created_at": _iso(row["created_at"]), "decided_at": _iso(row.get("decided_at")),
    }


def _source_out(row: dict[str, Any], today: date) -> dict[str, Any]:
    out = dict(row)
    out["last_updated"] = _iso(out["last_updated"])
    out["freshness"] = with_freshness(row, today)["freshness"]
    return out


# ----- health, auth, catalogue (public) -----------------------------------------
@app.get("/health", tags=["health"], summary="Liveness and database check")
def health(request: Request) -> dict:
    with request.app.state.pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok", "service": "control-plane", "domains": len(request.app.state.store.list_domains())}


@app.post("/v1/auth/login", tags=["auth"], response_model=TokenResponse,
          summary="Synthetic demo login (no password)",
          responses={404: {"description": "Demo login disabled, or unknown identity"}})
def login(body: LoginRequest, request: Request) -> TokenResponse:
    """Issues a signed token for a synthetic identity from identities.json. Disabled when DEMO_IDENTITY_ENABLED=false."""
    settings = request.app.state.settings
    if not settings.demo_identity_enabled:
        raise HTTPException(status_code=404, detail="demo identities are disabled")
    identity = request.app.state.identities.get(body.user_id)
    if identity is None:
        raise HTTPException(status_code=404, detail="unknown demo identity")
    token = issue_token({"sub": identity["user_id"], "name": identity["name"], "roles": identity["roles"]},
                        settings.identity_secret, TOKEN_TTL_SECONDS)
    return TokenResponse(access_token=token, expires_in=TOKEN_TTL_SECONDS, subject_id=identity["user_id"],
                         display_name=identity["name"], roles=identity["roles"])


@app.get("/v1/catalogue", tags=["catalogue"], summary="Platform service catalogue (PRD section 5, item 1)")
def service_catalogue() -> list[dict[str, object]]:
    return catalogue()


@app.get("/v1/raci", tags=["catalogue"], summary="RACI matrix, initial proposal from the PRD (section 6)")
def raci() -> dict[str, Any]:
    return {"roles": raci_agent.ROLES, "matrix": raci_agent.RACI,
            "note": "Initial proposal. The final assignment must be agreed by the organization."}


@app.get("/v1/service-tiers", tags=["catalogue"], summary="Service tiers with SLO and support commitments")
def service_tiers() -> dict[str, Any]:
    return SERVICE_TIERS


@app.get("/v1/lifecycle", tags=["catalogue"], summary="Lifecycle states, stages and the kinds of transition")
def lifecycle() -> dict[str, Any]:
    return {
        "states": lifecycle_agent.LIFECYCLE_STATES,
        "stages": lifecycle_agent.onboarding_stages(),
        "manual": sorted(lifecycle_agent.MANUAL),
        "release": sorted(lifecycle_agent.RELEASE),
        "model_change": sorted(lifecycle_agent.MODEL_CHANGE),
        "retirement_from": sorted(lifecycle_agent.RETIREMENT_FROM),
    }


# ----- domains and lifecycle -------------------------------------------------------
@app.get("/v1/domains", tags=["domains"], summary="All domain products")
def list_domains(request: Request, _claims: dict = Depends(current_claims)) -> list[dict[str, Any]]:
    return [_domain_out(r) for r in request.app.state.store.list_domains()]


@app.get("/v1/domains/{domain_id}", tags=["domains"], summary="One domain product with its lifecycle history",
         responses={404: {"description": "Unknown domain"}})
def get_domain(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    history = [{**e, "event_time": _iso(e["event_time"])} for e in request.app.state.store.lifecycle_events(domain_id)]
    return {**_domain_out(row), "lifecycle_history": history}


@app.post(
    "/v1/domains",
    tags=["domains"],
    status_code=201,
    summary="Register a domain product: business case, owners, risk, cost centre; the platform assigns a service tier",
    responses={409: {"description": "Domain already registered"}, 422: {"description": "Platform registration rules failed"}},
)
def register_domain(body: DomainCreate, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """Platform fit assessment (PRD section 8, step 2). The service tier comes from risk and cohort size."""
    require_any(claims, ["platform_owner"])
    store: ControlStore = request.app.state.store
    if store.get_domain(body.domain_id):
        raise HTTPException(status_code=409, detail="domain already registered")
    payload = body.model_dump()
    errors = validate_registration(payload)
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    tier, rationale = assign_tier(risk_tier=body.risk_tier, cohort_size=body.cohort_size)
    store.insert_domain({**payload, "service_tier": tier})
    _audit(request, request_id=str(uuid.uuid4()), domain_id=body.domain_id, subject_id=claims["sub"],
           action="domain.register", resource=f"domain:{body.domain_id}", decision="allow",
           reason_code="REGISTERED", detail={"service_tier": tier, "rationale": rationale})
    return {**_domain_out(store.get_domain(body.domain_id)), "fit_assessment": {"service_tier": tier, "rationale": rationale}}


@app.post(
    "/v1/domains/{domain_id}/lifecycle",
    tags=["domains"],
    summary="Move a domain through the manual lifecycle steps",
    responses={409: {"description": "Transition not allowed from the current state"},
               422: {"description": "Precondition missing, for example no source or no document"}},
)
def change_lifecycle(domain_id: str, body: LifecycleChange, request: Request,
                     claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """Production is reached only through an approved release; retirement only through the retirement workflow."""
    row = _get_domain(request, domain_id)
    allowed_roles = ["platform_owner", f"domain_owner:{domain_id}"]
    if body.to_state == "suspended":
        allowed_roles.append("security_lead")
    require_any(claims, allowed_roles)
    current = row["lifecycle_state"]
    error = lifecycle_agent.transition_error(current, body.to_state, "manual")
    if error:
        raise HTTPException(status_code=409, detail=error)
    try:
        documents = int(request.app.state.data.metrics().get(domain_id, {}).get("documents", 0))
    except DataPlaneError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    active = [s for s in request.app.state.store.list_sources(domain_id)]
    problems = lifecycle_agent.manual_precondition_errors(current, body.to_state, active_sources=len(active),
                                                          documents=documents)
    if problems:
        raise HTTPException(status_code=422, detail=problems)
    request.app.state.store.set_state(domain_id, body.to_state, actor=claims["sub"], reason=body.reason,
                                      from_state=current)
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="lifecycle.change", resource=f"domain:{domain_id}", decision="allow",
           reason_code=body.to_state.upper(), detail={"from": current, "to": body.to_state, "reason": body.reason})
    return _domain_out(request.app.state.store.get_domain(domain_id))


@app.post(
    "/v1/domains/{domain_id}/model-change",
    tags=["domains"],
    summary="Change the embedding model of a domain (model/index change review)",
    responses={409: {"description": "No change, or the domain is not serving"}, 422: {"description": "Unsupported model"}},
)
def change_model(domain_id: str, body: ModelChange, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """Changing the model moves the domain to `change`. The data plane then refuses queries whose index was
    built with another model (MODEL_INDEX_DRIFT) until the index is rebuilt and released again. Setting the
    model back to the last released one returns the domain to production (a rollback)."""
    row = _get_domain(request, domain_id)
    require_any(claims, ["platform_owner", f"domain_owner:{domain_id}"])
    if body.embedding_model not in ALLOWED_MODELS:
        raise HTTPException(status_code=422, detail=f"embedding model must be one of {sorted(ALLOWED_MODELS)}")
    if body.embedding_model == row["embedding_model"]:
        raise HTTPException(status_code=409, detail="the domain already uses this embedding model")
    current = row["lifecycle_state"]
    if current not in ("pilot", "production", "change"):
        raise HTTPException(status_code=409, detail=f"model change not allowed in state {current}")
    store: ControlStore = request.app.state.store
    rollback = body.embedding_model == row.get("released_embedding_model") and current == "change"
    target, actor = ("production", "release") if rollback else ("change", "model_change")
    if target != current:
        error = lifecycle_agent.transition_error(current, target, actor)
        if error:
            raise HTTPException(status_code=409, detail=error)
    store.update_domain(domain_id, embedding_model=body.embedding_model)
    if target != current:
        store.set_state(domain_id, target, actor=claims["sub"], reason=body.reason, from_state=current)
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="model.change", resource=f"domain:{domain_id}", decision="allow", reason_code="MODEL_CHANGED",
           detail={"from": row["embedding_model"], "to": body.embedding_model, "reason": body.reason})
    return _domain_out(store.get_domain(domain_id))


@app.get("/v1/domains/{domain_id}/onboarding", tags=["domains"], summary="Onboarding plan: stages, lead time, coverage")
def onboarding(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    store: ControlStore = request.app.state.store
    sources = store.list_sources(domain_id)
    releases = store.list_releases(domain_id)
    return onboarding_agent.onboarding_plan(domain=row, sources=sources, releases=[_release_out(r) for r in releases])


# ----- sources and grants -------------------------------------------------------------
@app.get("/v1/domains/{domain_id}/sources", tags=["sources"], summary="Registered sources with freshness status")
def list_sources(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> list[dict[str, Any]]:
    _get_domain(request, domain_id)
    today = date.today()
    return [_source_out(r, today) for r in request.app.state.store.list_sources(domain_id)]


@app.post(
    "/v1/domains/{domain_id}/sources",
    tags=["sources"],
    status_code=201,
    summary="Register a source with its authoritative owner, classification and deletion contract",
    responses={409: {"description": "Source id already registered, or the domain is retired"},
               422: {"description": "Source rules failed (role owner, cross-domain scope, future date)"}},
)
def register_source(domain_id: str, body: SourceCreate, request: Request,
                    claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    require_any(claims, [f"data_steward:{domain_id}", f"domain_owner:{domain_id}", "platform_owner"])
    if row["lifecycle_state"] == "retired":
        raise HTTPException(status_code=409, detail="a retired domain takes no new sources")
    store: ControlStore = request.app.state.store
    errors = validate_source(body.model_dump(), domain_id=domain_id, today=date.today())
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    if store.get_source(body.source_id):
        raise HTTPException(status_code=409, detail="source already registered")
    store.insert_source(domain_id, body.model_dump(), registered_by=claims["sub"])
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="source.register", resource=f"source:{body.source_id}", decision="allow", reason_code="REGISTERED",
           detail={"classification": body.classification, "owner": body.authoritative_owner})
    return _source_out(store.get_source(body.source_id), date.today())


@app.get("/v1/domains/{domain_id}/grants", tags=["grants"], summary="Grants for a domain (active and revoked)")
def list_grants(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> list[dict[str, Any]]:
    _get_domain(request, domain_id)
    rows = request.app.state.store.active_grants(domain_id)
    return [{**r, "granted_at": _iso(r["granted_at"]), "revoked_at": _iso(r["revoked_at"])} for r in rows]


@app.post(
    "/v1/domains/{domain_id}/grants",
    tags=["grants"],
    status_code=201,
    summary="Grant a subject read access to a domain",
    responses={404: {"description": "Unknown subject"},
               422: {"description": "The subject's identity record holds no reader role for this domain"}},
)
def grant_access(domain_id: str, body: GrantCreate, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    require_any(claims, [f"domain_owner:{domain_id}", "platform_owner"])
    if row["lifecycle_state"] == "retired":
        raise HTTPException(status_code=409, detail="a retired domain grants no access")
    identity = request.app.state.identities.get(body.subject_id)
    if identity is None:
        raise HTTPException(status_code=404, detail="unknown subject")
    if f"reader:{domain_id}" not in identity["roles"]:
        raise HTTPException(status_code=422, detail=f"subject holds no reader:{domain_id} entitlement")
    created = request.app.state.store.add_grant(body.subject_id, domain_id, body.role, claims["sub"])
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=body.subject_id,
           action="grant.add", resource=f"domain:{domain_id}", decision="allow",
           reason_code="GRANTED" if created else "ALREADY_ACTIVE", detail={"granted_by": claims["sub"]})
    return {"subject_id": body.subject_id, "domain_id": domain_id, "role": body.role, "created": created}


@app.post(
    "/v1/domains/{domain_id}/grants/{subject_id}/revoke",
    tags=["grants"],
    summary="Revoke a subject's access to a domain (takes effect at the next decision)",
)
def revoke_access(domain_id: str, subject_id: str, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    _get_domain(request, domain_id)
    require_any(claims, [f"domain_owner:{domain_id}", "platform_owner", "security_lead"])
    count = request.app.state.store.revoke_grants(domain_id, subject_id)
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=subject_id, action="grant.revoke",
           resource=f"domain:{domain_id}", decision="allow", reason_code="REVOKED", detail={"revoked": count})
    return {"subject_id": subject_id, "domain_id": domain_id, "revoked": count}


# ----- policy decisions (data plane) ----------------------------------------------------
@app.post(
    "/v1/decisions",
    tags=["decisions"],
    response_model=SignedDecision,
    summary="Evaluate and sign an access decision for the calling subject and one domain",
    responses={401: {"description": "Missing or invalid user token, or service credentials rejected"}},
)
def decide(body: DecisionRequest, request: Request, claims: dict = Depends(current_claims),
           _svc: None = Depends(require_service)) -> SignedDecision:
    """The subject comes from the verified user token, never from the body. Denials are returned as signed
    decisions with allow=false and a reason_code; the data plane enforces them."""
    store: ControlStore = request.app.state.store
    row = store.get_domain(body.domain_id)
    domain = None
    if row is not None:
        domain = {k: row[k] for k in ("risk_tier", "lifecycle_state", "embedding_model", "corpus_version", "index_version")}
    grant = store.grant_active(claims["sub"], body.domain_id) if row is not None else False
    settings = request.app.state.settings
    decision = evaluate_access(
        domain=domain, subject=claims, request=body, grant_active=grant, now=time.time(),
        decision_ttl_seconds=settings.decision_ttl_seconds, high_risk_ttl_seconds=settings.high_risk_ttl_seconds,
    )
    request.app.state.audit.record(
        request_id=body.request_id, service_identity="control-plane", domain_id=body.domain_id,
        subject_id=claims["sub"], action="access.decision", resource=f"domain:{body.domain_id}",
        decision="allow" if decision.allow else "deny", reason_code=decision.reason_code,
        policy_version=decision.policy_version, detail={"classification": body.classification,
                                                       "decision_id": decision.decision_id,
                                                       "caller_service": SERVICE_IDENTITY},
    )
    return sign_decision(decision, settings.decision_signing_key)


# ----- releases and gates ---------------------------------------------------------------
@app.post(
    "/v1/domains/{domain_id}/releases",
    tags=["releases"],
    status_code=201,
    summary="Submit a product release: the seven gates run now against the evaluation run",
    responses={409: {"description": "Domain not ready to release, or release id already used"},
               422: {"description": "Unknown evaluation run"}},
)
def submit_release(domain_id: str, body: ReleaseCreate, request: Request,
                   claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """Gate results are stored with the release. A failed release can be fixed and resubmitted with a new version."""
    row = _get_domain(request, domain_id)
    require_any(claims, [f"data_steward:{domain_id}", f"domain_owner:{domain_id}", "platform_owner"])
    if row["lifecycle_state"] not in ("pilot", "production", "change", "suspended"):
        raise HTTPException(status_code=409, detail=f"domain in state {row['lifecycle_state']} cannot be released")
    store: ControlStore = request.app.state.store
    release_id = f"rel-{domain_id}-{body.product_version}"
    if store.get_release(release_id):
        raise HTTPException(status_code=409, detail=f"release {release_id} already submitted")
    try:
        evaluation = request.app.state.data.evaluation(body.evaluation_run_id)
    except DataPlaneError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if evaluation is None or evaluation.get("domain_id") != domain_id:
        raise HTTPException(status_code=422, detail="unknown evaluation run for this domain")
    today = date.today()
    sources = [with_freshness({**s, "classification": s["classification"]}, today) for s in store.list_sources(domain_id)]
    tier = tier_targets(row["service_tier"])
    release = body.model_dump()
    gates = release_gate_agent.evaluate_gates(domain=dict(row), sources=sources, release=release,
                                              evaluation=evaluation, tier_targets=tier)
    passed = release_gate_agent.all_passed(gates)
    restricted = any(s["classification"] == "restricted" for s in sources)
    required = raci_agent.required_release_approvers(domain_id=domain_id, service_tier=row["service_tier"],
                                                     has_restricted_sources=restricted)
    store.insert_release({
        "release_id": release_id, "domain_id": domain_id, "product_version": body.product_version,
        "corpus_version": body.corpus_version, "index_version": body.index_version,
        "evaluation_run_id": body.evaluation_run_id, "evidence": {**release, "evaluation": {
            k: evaluation.get(k) for k in ("embedding_model", "hit_rate", "refusal_accuracy", "groundedness",
                                           "p95_latency_ms", "cross_domain_probes", "cross_domain_denied",
                                           "cross_domain_leaks", "restricted_probe_total", "restricted_probe_clean")}},
        "submitted_by": claims["sub"], "status": "gates_passed" if passed else "gates_failed",
        "gate_results": gates, "required_approvals": required,
    })
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="release.submit", resource=f"release:{release_id}", decision="allow" if passed else "deny",
           reason_code="GATES_PASSED" if passed else "GATES_FAILED",
           detail={"failed": [g["gate"] for g in gates if not g["passed"]]})
    return _release_out(store.get_release(release_id))


@app.get("/v1/domains/{domain_id}/releases", tags=["releases"], summary="Release history for a domain")
def list_releases(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> list[dict[str, Any]]:
    _get_domain(request, domain_id)
    return [_release_out(r) for r in request.app.state.store.list_releases(domain_id)]


@app.get("/v1/releases/{release_id}", tags=["releases"], summary="One release with gate results and approvals",
         responses={404: {"description": "Unknown release"}})
def get_release(release_id: str, request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = request.app.state.store.get_release(release_id)
    if row is None:
        raise HTTPException(status_code=404, detail="unknown release")
    return _release_out(row)


@app.post(
    "/v1/releases/{release_id}/approvals",
    tags=["releases"],
    summary="Record one RACI approval for a release that passed its gates",
    responses={403: {"description": "Maker-checker: the submitter cannot approve, or the caller holds no pending role"},
               409: {"description": "Release gates did not pass, or the release is already decided"}},
)
def approve_release(release_id: str, body: ApprovalCreate, request: Request,
                    claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """When the last required approval is in, the release is released, the domain moves to production,
    and the release's corpus and index versions become the domain's live versions."""
    store: ControlStore = request.app.state.store
    rel = store.get_release(release_id)
    if rel is None:
        raise HTTPException(status_code=404, detail="unknown release")
    if rel["status"] != "gates_passed":
        raise HTTPException(status_code=409, detail=f"release is {rel['status']}; approvals are taken only after gates pass")
    if claims["sub"] == rel["submitted_by"]:
        raise HTTPException(status_code=403, detail="maker-checker: the submitter cannot approve their own release")
    approved = {a["role"] for a in rel["approvals"]}
    pending = raci_agent.missing_approvals(rel["required_approvals"], list(approved))
    mine = [r for r in pending if r in claims.get("roles", [])]
    if not mine:
        raise HTTPException(status_code=403, detail="none of your roles is a pending approval for this release")
    approvals = rel["approvals"] + [{"role": mine[0], "by": claims["sub"], "at": datetime.now(timezone.utc).isoformat(),
                                     "note": body.note}]
    still = raci_agent.missing_approvals(rel["required_approvals"], [a["role"] for a in approvals])
    if not still:
        domain = store.get_domain(rel["domain_id"])
        store.update_release(release_id, approvals=approvals, status="released",
                             decided_at=datetime.now(timezone.utc))
        extra = {"corpus_version": rel["corpus_version"], "index_version": rel["index_version"],
                 "released_embedding_model": domain["embedding_model"],
                 "on_call_owner": rel["evidence"].get("on_call_owner"),
                 "dashboards_url": rel["evidence"].get("dashboards_url"),
                 "rollback_plan": rel["evidence"].get("rollback_plan")}
        if domain["lifecycle_state"] != "production":
            error = lifecycle_agent.transition_error(domain["lifecycle_state"], "production", "release")
            if error:
                raise HTTPException(status_code=409, detail=error)
            store.set_state(rel["domain_id"], "production", actor=claims["sub"],
                            reason=f"release {rel['product_version']} approved", from_state=domain["lifecycle_state"],
                            extra={**extra, "launched_at": datetime.now(timezone.utc)})
        else:
            store.update_domain(rel["domain_id"], **extra)
        status = "released"
    else:
        store.update_release(release_id, approvals=approvals)
        status = "gates_passed"
    _audit(request, request_id=str(uuid.uuid4()), domain_id=rel["domain_id"], subject_id=claims["sub"],
           action="release.approve", resource=f"release:{release_id}", decision="allow", reason_code=mine[0].upper().replace(":", "_"),
           detail={"still_pending": still, "status": status})
    return _release_out(store.get_release(release_id))


@app.post("/v1/releases/{release_id}/reject", tags=["releases"], summary="Reject a release (any required approver)",
          responses={403: {"description": "Caller holds no required approver role"}})
def reject_release(release_id: str, body: RejectCreate, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    store: ControlStore = request.app.state.store
    rel = store.get_release(release_id)
    if rel is None:
        raise HTTPException(status_code=404, detail="unknown release")
    if rel["status"] in ("released", "rejected"):
        raise HTTPException(status_code=409, detail=f"release already {rel['status']}")
    if not any(r in claims.get("roles", []) for r in rel["required_approvals"]):
        raise HTTPException(status_code=403, detail="caller holds no required approver role for this release")
    store.update_release(release_id, status="rejected", decided_at=datetime.now(timezone.utc))
    _audit(request, request_id=str(uuid.uuid4()), domain_id=rel["domain_id"], subject_id=claims["sub"],
           action="release.reject", resource=f"release:{release_id}", decision="deny", reason_code="REJECTED",
           detail={"reason": body.reason})
    return _release_out(store.get_release(release_id))


# ----- reporting ---------------------------------------------------------------------------
@app.get("/v1/slo-report", tags=["reporting"], summary="SLO attainment per domain against its service tier")
def slo_report(request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    store: ControlStore = request.app.state.store
    today = date.today()
    domains = []
    for row in store.list_domains():
        if row["lifecycle_state"] in ("proposal", "discovery", "onboarding"):
            continue
        try:
            logs = request.app.state.data.query_log(row["domain_id"])
        except DataPlaneError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        sources = [{**s, "last_updated": s["last_updated"]} for s in store.list_sources(row["domain_id"])]
        report = slo_agent.slo_report(tier_targets=tier_targets(row["service_tier"]), query_rows=logs,
                                      sources=sources, today=today)
        domains.append({"domain_id": row["domain_id"], "service_tier": row["service_tier"],
                        "lifecycle_state": row["lifecycle_state"], **report})
    return {"generated_on": today.isoformat(), "domains": domains}


@app.get("/v1/cost-allocation", tags=["reporting"], summary="Cost per domain: direct cost, shared pool allocation, budget use")
def cost_allocation(request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    store: ControlStore = request.app.state.store
    try:
        metrics = request.app.state.data.metrics()
    except DataPlaneError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    domains = []
    for row in store.list_domains():
        if row["lifecycle_state"] == "proposal":
            continue
        m = metrics.get(row["domain_id"], {"queries": 0, "query_cost_usd": 0.0, "chunks": 0})
        domains.append({"domain_id": row["domain_id"], "cost_centre": row["cost_centre"],
                        "monthly_budget_usd": float(row["monthly_budget_usd"]), "queries": m["queries"],
                        "query_cost_usd": m["query_cost_usd"], "chunks": m["chunks"]})
    shared = store.shared_costs()
    shared_total = float(sum(float(s["monthly_usd"]) for s in shared))
    settings = request.app.state.settings
    result = cost_allocation_agent.allocate(domains, shared_total, settings.storage_usd_per_1k_chunks_month)
    return {
        **result,
        "method": "Direct cost = query cost (embedding and generation tokens) + storage for the domain's chunks. "
                  "The shared platform pool is allocated by each domain's share of queries (equal split if none).",
        "shared_pool": shared,
        "tco_monthly_usd": result["total_usd"],
    }


# ----- incidents ---------------------------------------------------------------------------
@app.post("/v1/incidents", tags=["incidents"], status_code=201,
          summary="Report an incident and get its accountable owner, responders and escalation path")
def report_incident(body: IncidentCreate, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    tier = None
    if body.domain_id:
        tier = _get_domain(request, body.domain_id)["service_tier"]
    route = route_incident(body.kind, tier)
    incident_id = f"inc-{uuid.uuid4().hex[:8]}"
    request.app.state.store.insert_incident({"incident_id": incident_id, "domain_id": body.domain_id, "kind": body.kind,
                                             "summary": body.summary, "route": route, "reported_by": claims["sub"]})
    _audit(request, request_id=str(uuid.uuid4()), domain_id=body.domain_id, subject_id=claims["sub"],
           action="incident.report", resource=f"incident:{incident_id}", decision="allow", reason_code=body.kind.upper(),
           detail={"accountable": route["accountable"]})
    return {"incident_id": incident_id, "kind": body.kind, "domain_id": body.domain_id, "route": route}


@app.get("/v1/incidents", tags=["incidents"], summary="Incidents with their routes")
def list_incidents(request: Request, _claims: dict = Depends(current_claims)) -> list[dict[str, Any]]:
    return [{**r, "created_at": _iso(r["created_at"])} for r in request.app.state.store.list_incidents()]


# ----- retirement ----------------------------------------------------------------------------
@app.post(
    "/v1/domains/{domain_id}/retirement/request",
    tags=["retirement"],
    status_code=201,
    summary="Request retirement of a domain product",
    responses={409: {"description": "State does not allow retirement, or a retirement is already open"}},
)
def request_retirement(domain_id: str, body: RetirementRequest, request: Request,
                       claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    require_any(claims, [f"domain_owner:{domain_id}", "platform_owner"])
    if row["lifecycle_state"] not in RETIREMENT_FROM:
        raise HTTPException(status_code=409, detail=f"retirement is not possible from state {row['lifecycle_state']}")
    store: ControlStore = request.app.state.store
    existing = store.get_retirement(domain_id)
    if existing and existing["status"] != "completed":
        raise HTTPException(status_code=409, detail="a retirement is already open for this domain")
    retirement_id = f"ret-{domain_id}-{uuid.uuid4().hex[:6]}"
    store.insert_retirement({"retirement_id": retirement_id, "domain_id": domain_id, "requested_by": claims["sub"]})
    store.update_retirement(retirement_id, evidence={"reason": body.reason})
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="retirement.request", resource=f"domain:{domain_id}", decision="allow", reason_code="REQUESTED",
           detail={"reason": body.reason})
    return _retirement_out(store.get_retirement(domain_id), row)


def _retirement_out(rt: dict[str, Any], domain: dict[str, Any]) -> dict[str, Any]:
    required = raci_agent.required_retirement_approvers(domain_id=domain["domain_id"])
    held = [a["role"] for a in rt["approvals"]]
    return {
        "retirement_id": rt["retirement_id"], "domain_id": rt["domain_id"], "status": rt["status"],
        "requested_by": rt["requested_by"], "required_approvals": required,
        "pending_approvals": raci_agent.missing_approvals(required, held), "approvals": rt["approvals"],
        "export_path": rt.get("export_path"), "export_sha256": rt.get("export_sha256"),
        "evidence": rt.get("evidence"), "created_at": _iso(rt["created_at"]), "completed_at": _iso(rt.get("completed_at")),
    }


@app.post("/v1/domains/{domain_id}/retirement/approve", tags=["retirement"],
          summary="Record one approval for an open retirement",
          responses={403: {"description": "Caller holds no pending approver role"}, 409: {"description": "No open retirement"}})
def approve_retirement(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    store: ControlStore = request.app.state.store
    rt = store.get_retirement(domain_id)
    if rt is None or rt["status"] != "requested":
        raise HTTPException(status_code=409, detail="no retirement awaiting approval")
    required = raci_agent.required_retirement_approvers(domain_id=domain_id)
    pending = raci_agent.missing_approvals(required, [a["role"] for a in rt["approvals"]])
    mine = [r for r in pending if r in claims.get("roles", [])]
    if not mine:
        raise HTTPException(status_code=403, detail="none of your roles is a pending approval for this retirement")
    approvals = rt["approvals"] + [{"role": mine[0], "by": claims["sub"], "at": datetime.now(timezone.utc).isoformat()}]
    status = "approved" if not raci_agent.missing_approvals(required, [a["role"] for a in approvals]) else "requested"
    store.update_retirement(rt["retirement_id"], approvals=approvals, status=status)
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="retirement.approve", resource=f"domain:{domain_id}", decision="allow", reason_code=mine[0].upper().replace(":", "_"))
    return _retirement_out(store.get_retirement(domain_id), row)


@app.post(
    "/v1/domains/{domain_id}/retirement/execute",
    tags=["retirement"],
    summary="Execute an approved retirement: export, revoke, purge, verify, record evidence",
    responses={403: {"description": "Platform owner role required"}, 409: {"description": "Retirement not approved"},
               502: {"description": "Data plane could not complete the purge; re-run to retry"}},
)
def execute_retirement(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> dict[str, Any]:
    """Order matters: export first (the purge deletes the query log), revoke access before deleting data
    (so nothing can be served while deletion runs), purge, then verify the counts are zero."""
    row = _get_domain(request, domain_id)
    require_any(claims, ["platform_owner"])
    store: ControlStore = request.app.state.store
    rt = store.get_retirement(domain_id)
    if rt is None or rt["status"] != "approved":
        raise HTTPException(status_code=409, detail="retirement is not approved")
    started = datetime.now(timezone.utc)
    settings = request.app.state.settings
    try:
        data_export = request.app.state.data.export(domain_id)
    except DataPlaneError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    bundle = retirement_agent.export_bundle(
        domain={k: row[k] for k in row.keys()}, sources=store.list_sources(domain_id),
        releases=[_release_out(r) for r in store.list_releases(domain_id)],
        lifecycle=[{**e, "event_time": _iso(e["event_time"])} for e in store.lifecycle_events(domain_id)],
        grants=[{**g, "granted_at": _iso(g["granted_at"]), "revoked_at": _iso(g["revoked_at"])}
                for g in store.active_grants(domain_id)],
        data_export=data_export,
    )
    export_dir = Path(settings.export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    export_path = export_dir / f"{domain_id}-{rt['retirement_id']}.json"
    export_path.write_bytes(bundle)  # the export is durable before anything is deleted
    export_sha = retirement_agent.sha256_hex(bundle)

    revoked = store.revoke_grants(domain_id)  # entitlement goes first, so nothing is served during deletion
    try:
        purge = request.app.state.data.purge(domain_id)
    except DataPlaneError as exc:
        raise HTTPException(status_code=502, detail=f"purge failed; grants are revoked and the export is kept: {exc}") from exc
    active_after = sum(1 for g in store.active_grants(domain_id) if g["revoked_at"] is None)
    evidence = retirement_agent.build_evidence(
        domain_id=domain_id, before=purge["before"], after=purge["after"], grants_revoked=revoked,
        grants_active_after=active_after, export_path=str(export_path), export_sha256=export_sha,
        executed_by=claims["sub"], started_at=started.isoformat(), completed_at=datetime.now(timezone.utc).isoformat(),
        approvals=[a["role"] for a in rt["approvals"]],
    )
    store.update_retirement(rt["retirement_id"], status="completed", evidence=evidence, export_path=str(export_path),
                            export_sha256=export_sha, completed_at=datetime.now(timezone.utc))
    store.set_state(domain_id, "retired", actor=claims["sub"], reason="retirement executed", from_state=row["lifecycle_state"])
    _audit(request, request_id=str(uuid.uuid4()), domain_id=domain_id, subject_id=claims["sub"],
           action="retirement.execute", resource=f"domain:{domain_id}", decision="allow",
           reason_code="VERIFIED" if evidence["verified"] else "NOT_VERIFIED",
           detail={"export_sha256": export_sha, "purged": evidence["purged"]})
    return _retirement_out(store.get_retirement(domain_id), store.get_domain(domain_id))


@app.get("/v1/domains/{domain_id}/retirement", tags=["retirement"], summary="Retirement record and deletion evidence",
         responses={404: {"description": "No retirement for this domain"}})
def get_retirement(domain_id: str, request: Request, _claims: dict = Depends(current_claims)) -> dict[str, Any]:
    row = _get_domain(request, domain_id)
    rt = request.app.state.store.get_retirement(domain_id)
    if rt is None:
        raise HTTPException(status_code=404, detail="no retirement for this domain")
    return _retirement_out(rt, row)


@app.get(
    "/v1/domains/{domain_id}/retirement/export",
    tags=["retirement"],
    summary="Download the export bundle written at retirement (its SHA-256 is in the evidence)",
    response_class=Response,
    responses={200: {"description": "The JSON export bundle", "content": {"application/json": {}}},
               403: {"description": "Requires platform_owner, security_lead or the domain owner"},
               404: {"description": "No completed retirement or export file for this domain"}},
)
def download_retirement_export(domain_id: str, request: Request, claims: dict = Depends(current_claims)) -> Response:
    _get_domain(request, domain_id)
    require_any(claims, ["platform_owner", "security_lead", f"domain_owner:{domain_id}"])
    rt = request.app.state.store.get_retirement(domain_id)
    if rt is None or rt["status"] != "completed" or not rt.get("export_path"):
        raise HTTPException(status_code=404, detail="no completed retirement export for this domain")
    path = Path(rt["export_path"])
    if not path.exists():
        raise HTTPException(status_code=404, detail="export file is missing from the export volume")
    return Response(content=path.read_bytes(), media_type="application/json",
                    headers={"X-Export-SHA256": rt["export_sha256"]})


# ----- audit and internal ----------------------------------------------------------------------
@app.get("/v1/audit/events", tags=["audit"], summary="Append-only audit events, newest first",
         responses={403: {"description": "Requires security_lead, service_desk or platform_owner"}})
def audit_events(request: Request, limit: int = Query(default=100, ge=1, le=500),
                 domain_id: str | None = Query(default=None), claims: dict = Depends(current_claims)) -> list[dict]:
    require_any(claims, ["security_lead", "service_desk", "platform_owner"])
    return request.app.state.audit.list_events(limit=limit, domain_id=domain_id)


@app.get("/v1/identities", tags=["auth"], summary="Synthetic identities and their roles (demo only)")
def identities(request: Request) -> list[dict[str, Any]]:
    if not request.app.state.settings.demo_identity_enabled:
        raise HTTPException(status_code=404, detail="demo identities are disabled")
    return [{"user_id": i["user_id"], "name": i["name"], "roles": i["roles"], "description": i.get("description", "")}
            for i in request.app.state.identities.values()]


@app.get("/internal/domains/{domain_id}/sources", tags=["internal"],
         summary="Authoritative source registry for ingestion validation",
         responses={401: {"description": "Service credentials rejected"}})
def internal_sources(domain_id: str, request: Request, _svc: None = Depends(require_service)) -> list[dict[str, Any]]:
    _get_domain(request, domain_id)
    return [{"source_id": s["source_id"], "domain_id": s["domain_id"], "classification": s["classification"],
             "status": "active"} for s in request.app.state.store.list_sources(domain_id)]
