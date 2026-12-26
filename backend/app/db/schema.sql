-- Chapter 100 schema. Idempotent: safe to run on every deploy (see app/db/migrate.py).
-- control: domain products, lifecycle, sources, grants, releases, retirements, incidents, costs
-- data:    per-domain documents and chunks (every row carries domain_id), answer cache, query log, evaluations
-- audit:   append-only evidence for every decision and governance action

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS control;
CREATE SCHEMA IF NOT EXISTS data;
CREATE SCHEMA IF NOT EXISTS audit;

-- ---------- control plane -------------------------------------------------
CREATE TABLE IF NOT EXISTS control.domains (
    domain_id          TEXT PRIMARY KEY CHECK (domain_id ~ '^[a-z][a-z0-9_]{1,31}$'),
    name               TEXT NOT NULL,
    business_case      TEXT NOT NULL DEFAULT '',
    business_owner     TEXT NOT NULL,
    technical_owner    TEXT NOT NULL,
    data_steward       TEXT NOT NULL,
    risk_tier          TEXT NOT NULL CHECK (risk_tier IN ('low', 'high')),
    service_tier       TEXT NOT NULL CHECK (service_tier IN ('development', 'standard_production', 'critical_production')),
    lifecycle_state    TEXT NOT NULL CHECK (lifecycle_state IN
                          ('proposal', 'discovery', 'onboarding', 'pilot', 'production', 'change', 'suspended', 'retired')),
    cost_centre        TEXT NOT NULL,
    monthly_budget_usd NUMERIC(12, 2) NOT NULL CHECK (monthly_budget_usd > 0),
    cohort_size        INT NOT NULL CHECK (cohort_size >= 0),
    embedding_model    TEXT NOT NULL,
    released_embedding_model TEXT,
    corpus_version     TEXT NOT NULL DEFAULT 'none',
    index_version      TEXT NOT NULL DEFAULT 'none',
    on_call_owner      TEXT,
    dashboards_url     TEXT,
    rollback_plan      TEXT,
    eval_thresholds    JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    launched_at        TIMESTAMPTZ,
    retired_at         TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS control.lifecycle_events (
    id          BIGSERIAL PRIMARY KEY,
    domain_id   TEXT NOT NULL REFERENCES control.domains (domain_id),
    from_state  TEXT,
    to_state    TEXT NOT NULL,
    actor       TEXT NOT NULL,
    reason      TEXT NOT NULL DEFAULT '',
    event_time  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS control.sources (
    source_id            TEXT PRIMARY KEY CHECK (source_id ~ '^[a-z][a-z0-9_-]{2,63}$'),
    domain_id            TEXT NOT NULL REFERENCES control.domains (domain_id),
    title                TEXT NOT NULL,
    authoritative_owner  TEXT NOT NULL,
    classification       TEXT NOT NULL CHECK (classification IN ('public', 'internal', 'restricted')),
    refresh_slo_days     INT NOT NULL CHECK (refresh_slo_days BETWEEN 1 AND 365),
    last_updated         DATE NOT NULL,
    retention_policy     TEXT NOT NULL,
    deletion_contract    TEXT NOT NULL,
    access_scope         TEXT[] NOT NULL,
    registered_by        TEXT NOT NULL,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sources_domain_idx ON control.sources (domain_id);

CREATE TABLE IF NOT EXISTS control.grants (
    id          BIGSERIAL PRIMARY KEY,
    subject_id  TEXT NOT NULL,
    domain_id   TEXT NOT NULL REFERENCES control.domains (domain_id),
    role        TEXT NOT NULL DEFAULT 'reader',
    granted_by  TEXT NOT NULL,
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at  TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_grant ON control.grants (subject_id, domain_id, role) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS control.releases (
    release_id          TEXT PRIMARY KEY,
    domain_id           TEXT NOT NULL REFERENCES control.domains (domain_id),
    product_version     TEXT NOT NULL,
    corpus_version      TEXT NOT NULL,
    index_version       TEXT NOT NULL,
    evaluation_run_id   TEXT NOT NULL,
    evidence            JSONB NOT NULL,
    submitted_by        TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('submitted', 'gates_failed', 'gates_passed', 'released', 'rejected')),
    gate_results        JSONB NOT NULL DEFAULT '[]'::jsonb,
    required_approvals  TEXT[] NOT NULL DEFAULT '{}',
    approvals           JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at          TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS control.incidents (
    incident_id  TEXT PRIMARY KEY,
    domain_id    TEXT REFERENCES control.domains (domain_id),
    kind         TEXT NOT NULL,
    summary      TEXT NOT NULL,
    route        JSONB NOT NULL,
    reported_by  TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS control.retirements (
    retirement_id  TEXT PRIMARY KEY,
    domain_id      TEXT NOT NULL REFERENCES control.domains (domain_id),
    status         TEXT NOT NULL CHECK (status IN ('requested', 'approved', 'completed')),
    requested_by   TEXT NOT NULL,
    approvals      JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence       JSONB,
    export_path    TEXT,
    export_sha256  TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at   TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS control.shared_platform_costs (
    item         TEXT PRIMARY KEY,
    owner        TEXT NOT NULL,
    monthly_usd  NUMERIC(12, 2) NOT NULL CHECK (monthly_usd >= 0)
);

-- ---------- audit (append-only evidence) ----------------------------------
CREATE TABLE IF NOT EXISTS audit.events (
    id                BIGSERIAL PRIMARY KEY,
    request_id        TEXT NOT NULL,
    service_identity  TEXT NOT NULL,
    domain_id         TEXT,
    subject_id        TEXT,
    action            TEXT NOT NULL,
    resource          TEXT NOT NULL,
    decision          TEXT NOT NULL,
    reason_code       TEXT,
    policy_version    TEXT,
    question_sha256   TEXT,
    event_time        TIMESTAMPTZ NOT NULL DEFAULT now(),
    detail            JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE OR REPLACE FUNCTION audit.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit events are append-only';
END;
$$;

DROP TRIGGER IF EXISTS audit_append_only ON audit.events;
CREATE TRIGGER audit_append_only
    BEFORE UPDATE OR DELETE ON audit.events
    FOR EACH ROW EXECUTE FUNCTION audit.reject_mutation();

-- ---------- data plane (per-domain corpus and vectors) --------------------
CREATE TABLE IF NOT EXISTS data.documents (
    doc_id           TEXT PRIMARY KEY,
    domain_id        TEXT NOT NULL,
    source_id        TEXT NOT NULL,
    title            TEXT NOT NULL,
    classification   TEXT NOT NULL,
    content_sha256   TEXT NOT NULL,
    embedding_model  TEXT NOT NULL,
    chunk_count      INT NOT NULL,
    ingested_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS documents_domain_idx ON data.documents (domain_id);

-- Dimension 1536 = text-embedding-3-large with `dimensions=1536` (pgvector HNSW limit is 2000).
CREATE TABLE IF NOT EXISTS data.chunks (
    id               BIGSERIAL PRIMARY KEY,
    doc_id           TEXT NOT NULL REFERENCES data.documents (doc_id) ON DELETE CASCADE,
    chunk_index      INT NOT NULL,
    domain_id        TEXT NOT NULL,
    source_id        TEXT NOT NULL,
    classification   TEXT NOT NULL,
    title            TEXT NOT NULL,
    content          TEXT NOT NULL,
    embedding        vector(1536) NOT NULL,
    embedding_model  TEXT NOT NULL,
    UNIQUE (doc_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS chunks_domain_idx ON data.chunks (domain_id, classification);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON data.chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS data.answer_cache (
    cache_key       TEXT PRIMARY KEY,
    domain_id       TEXT NOT NULL,
    question_sha256 TEXT NOT NULL,
    answer          JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS answer_cache_domain_idx ON data.answer_cache (domain_id);

CREATE TABLE IF NOT EXISTS data.query_log (
    id             BIGSERIAL PRIMARY KEY,
    request_id     TEXT NOT NULL,
    domain_id      TEXT NOT NULL,
    subject_id     TEXT,
    allowed        BOOLEAN NOT NULL,
    reason_code    TEXT NOT NULL,
    latency_ms     NUMERIC(10, 2) NOT NULL,
    input_tokens   INT NOT NULL DEFAULT 0,
    output_tokens  INT NOT NULL DEFAULT 0,
    cost_usd       NUMERIC(12, 6) NOT NULL DEFAULT 0,
    groundedness   NUMERIC(5, 4),
    cache_hit      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS query_log_domain_idx ON data.query_log (domain_id, created_at);

CREATE TABLE IF NOT EXISTS data.evaluation_runs (
    run_id              TEXT PRIMARY KEY,
    domain_id           TEXT NOT NULL,
    corpus_version      TEXT NOT NULL,
    index_version       TEXT NOT NULL,
    embedding_model     TEXT NOT NULL,
    answerable_total    INT NOT NULL,
    answerable_hits     INT NOT NULL,
    unanswerable_total  INT NOT NULL,
    refusals_correct    INT NOT NULL,
    groundedness        NUMERIC(5, 4) NOT NULL,
    p95_latency_ms     NUMERIC(10, 2) NOT NULL,
    avg_cost_usd        NUMERIC(12, 6) NOT NULL,
    cross_domain_probes INT NOT NULL,
    cross_domain_denied INT NOT NULL,
    cross_domain_leaks  INT NOT NULL,
    results             JSONB NOT NULL,
    run_by              TEXT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
