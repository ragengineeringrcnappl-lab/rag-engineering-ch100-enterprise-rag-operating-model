"""Typed contracts for the operating model. Field names follow the PRD (Chapter 100, section 7):
KnowledgeProduct, SourceRegistration, ReleaseEvidence. Extra fields are documented in ADR-001.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RiskTier = Literal["low", "high"]
ServiceTier = Literal["development", "standard_production", "critical_production"]
LifecycleState = Literal[
    "proposal", "discovery", "onboarding", "pilot", "production", "change", "suspended", "retired"
]
SourceClassification = Literal["public", "internal", "restricted"]
Classification = Literal["public", "internal", "restricted"]
IncidentKind = Literal["source_defect", "policy_defect", "platform_incident", "answer_quality_regression"]


class LoginRequest(BaseModel):
    user_id: str = Field(description="Synthetic demo identity id, e.g. store-lee", examples=["store-lee"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    subject_id: str
    display_name: str
    roles: list[str]


class DomainCreate(BaseModel):
    domain_id: str = Field(min_length=2, max_length=32, pattern=r"^[a-z][a-z0-9_]{1,31}$",
                           examples=["store_ops"])
    name: str = Field(min_length=3, max_length=120)
    business_case: str = Field(default="", max_length=1000)
    business_owner: str = Field(min_length=3)
    technical_owner: str = Field(min_length=3)
    data_steward: str = Field(min_length=3)
    risk_tier: RiskTier = "low"
    cohort_size: int = Field(ge=0, le=500000)
    cost_centre: str = Field(min_length=3, max_length=32, examples=["CC-STORE-100"])
    monthly_budget_usd: float = Field(gt=0, le=1000000)
    embedding_model: str = Field(default="local-hash-1536", min_length=3)
    eval_thresholds: dict[str, float] = Field(default_factory=dict)


class FitAssessment(BaseModel):
    service_tier: ServiceTier
    rationale: list[str]


class DomainOut(BaseModel):
    domain_id: str
    name: str
    business_owner: str
    technical_owner: str
    data_steward: str
    risk_tier: RiskTier
    service_tier: ServiceTier
    lifecycle_state: LifecycleState
    cost_centre: str
    monthly_budget_usd: float
    cohort_size: int
    embedding_model: str
    corpus_version: str
    index_version: str
    on_call_owner: str | None = None
    dashboards_url: str | None = None
    rollback_plan: str | None = None
    eval_thresholds: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    launched_at: str | None = None
    retired_at: str | None = None


class LifecycleChange(BaseModel):
    to_state: LifecycleState
    reason: str = Field(min_length=3, max_length=300)


class ModelChange(BaseModel):
    embedding_model: str = Field(min_length=3, max_length=64, examples=["local-hash-1536"])
    reason: str = Field(min_length=3, max_length=300)


class SourceCreate(BaseModel):
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{2,63}$", examples=["sop-store-returns"])
    title: str = Field(min_length=3, max_length=160)
    authoritative_owner: str = Field(min_length=3, description="Named person accountable for the source")
    classification: SourceClassification
    refresh_slo_days: int = Field(ge=1, le=365)
    last_updated: str = Field(description="ISO date of the last authoritative update, YYYY-MM-DD")
    retention_policy: str = Field(min_length=5, max_length=200)
    deletion_contract: str = Field(min_length=5, max_length=300)
    access_scope: list[str] = Field(min_length=1, description="Roles allowed to read this source")


class SourceOut(SourceCreate):
    domain_id: str
    registered_by: str
    freshness: str | None = Field(default=None, description="fresh | stale, relative to refresh_slo_days")


class GrantCreate(BaseModel):
    subject_id: str
    role: str = Field(default="reader", pattern=r"^reader$")


class ReleaseCreate(BaseModel):
    product_version: str = Field(pattern=r"^\d+\.\d+\.\d+$", examples=["1.0.0"])
    corpus_version: str = Field(description="Corpus version the team is releasing (from the ingestion report)")
    index_version: str = Field(description="Index version the team is releasing (from the ingestion report)")
    evaluation_run_id: str = Field(description="Run id returned by POST /v1/domains/{domain_id}/evaluations on the data plane")
    cost_review: dict[str, Any] = Field(description="estimated_monthly_usd and reviewed_by (FinOps)")
    on_call_owner: str = Field(min_length=3)
    dashboards_url: str = Field(min_length=8)
    rollback_plan: str = Field(min_length=10, max_length=400)


class ApprovalCreate(BaseModel):
    note: str = Field(default="", max_length=300)


class RejectCreate(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class IncidentCreate(BaseModel):
    domain_id: str | None = None
    kind: IncidentKind
    summary: str = Field(min_length=5, max_length=300)


class RetirementRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


class DecisionRequest(BaseModel):
    """Body of POST /v1/decisions. The subject is taken from the verified user token, never from the body."""

    request_id: str
    domain_id: str
    classification: Classification = "public"
    embedding_model: str | None = Field(default=None, description="Model the caller's index was built with")


class PolicyDecision(BaseModel):
    decision_id: str
    subject_id: str
    domain_id: str
    allow: bool
    reason_code: str
    policy_version: str
    risk_tier: RiskTier
    allowed_classifications: list[Classification]
    embedding_model: str
    corpus_version: str
    index_version: str
    max_input_tokens: int
    max_output_tokens: int
    max_cost: float
    issued_at: float
    expires_at: float


class SignedDecision(BaseModel):
    """Integrity-protected decision envelope. The data plane verifies it before any retrieval."""

    decision: PolicyDecision
    alg: str = "HMAC-SHA256"
    kid: str
    signature: str


class Citation(BaseModel):
    doc_id: str
    source_id: str
    title: str
    classification: str
    chunk_index: int
    score: float


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000, examples=["How do I process a return without a receipt?"])
    classification: Classification = Field(default="public", description="Highest classification the caller asks for.")
    top_k: int = Field(default=4, ge=1, le=10)


class QueryResponse(BaseModel):
    request_id: str
    domain_id: str
    allowed: bool
    reason_code: str
    decision_id: str | None = None
    policy_version: str | None = None
    answer: str | None = None
    refused: bool = False
    model_id: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    index_version: str | None = None
    groundedness: float | None = None
    cache_hit: bool = False
    latency_ms: float


class IngestReport(BaseModel):
    domain_id: str
    documents_seen: int
    documents_ingested: int
    documents_skipped: int
    chunks_written: int
    corpus_version: str
    index_version: str
    embedding_model: str


class InlineDocument(BaseModel):
    doc_id: str = Field(min_length=3, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]{2,63}$")
    source_id: str
    title: str = Field(min_length=3, max_length=160)
    text: str = Field(min_length=20, max_length=20000)


class DocumentUpload(BaseModel):
    documents: list[InlineDocument] = Field(min_length=1, max_length=50)


class EvaluationReport(BaseModel):
    run_id: str
    domain_id: str
    corpus_version: str
    index_version: str
    embedding_model: str
    answerable_total: int
    answerable_hits: int
    hit_rate: float
    unanswerable_total: int
    refusals_correct: int
    refusal_accuracy: float
    groundedness: float
    p95_latency_ms: float
    avg_cost_usd: float
    cross_domain_probes: int
    cross_domain_denied: int
    cross_domain_leaks: int
    created_at: str
