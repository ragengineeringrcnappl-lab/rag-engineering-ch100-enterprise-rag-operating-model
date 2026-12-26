"""Platform service catalogue (PRD section 5, item 1). Every domain product consumes these services
through the same contracts; a domain never builds its own copy of identity, policy or ingestion.
"""

from __future__ import annotations

SERVICE_CATALOGUE: list[dict[str, object]] = [
    {
        "service": "identity",
        "owner_role": "platform_owner",
        "provides": "Signed user tokens (demo issuer here; Microsoft Entra ID OIDC in production) and role claims.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: POST /v1/auth/login",
        "code": "app/security/tokens.py, app/control_plane/identity_store.py",
    },
    {
        "service": "policy-decision",
        "owner_role": "platform_owner",
        "provides": "Per-domain access decisions, signed with HMAC; domain lifecycle and grant checks.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: POST /v1/decisions",
        "code": "app/agents/policy_agent.py",
    },
    {
        "service": "source-registry",
        "owner_role": "data_steward",
        "provides": "Registered sources with owner, classification, freshness, retention and deletion contract.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: /v1/domains/{domain_id}/sources",
        "code": "app/agents/source_steward_agent.py",
    },
    {
        "service": "ingestion",
        "owner_role": "platform_owner",
        "provides": "Validate against the registry, chunk (LangChain), embed, upsert with domain_id.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "data: POST /v1/domains/{domain_id}/ingest and /documents",
        "code": "app/agents/ingestion_agent.py, app/ingestion/pipeline.py",
    },
    {
        "service": "retrieval",
        "owner_role": "platform_owner",
        "provides": "Domain-filtered pgvector similarity search. The domain filter is mandatory.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "data: POST /v1/domains/{domain_id}/query",
        "code": "app/agents/retrieval_agent.py",
    },
    {
        "service": "generation",
        "owner_role": "platform_owner",
        "provides": "Grounded answers with citations under token budgets (extractive offline, Azure chat optional).",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "data: POST /v1/domains/{domain_id}/query",
        "code": "app/agents/generation_agent.py, app/llm/answerer.py",
    },
    {
        "service": "evaluation",
        "owner_role": "evaluation_lead",
        "provides": "Domain evaluation sets, hit rate, refusal accuracy, groundedness, cross-domain probes.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "data: POST /v1/domains/{domain_id}/evaluations",
        "code": "app/agents/evaluation_agent.py",
    },
    {
        "service": "release-gates",
        "owner_role": "platform_owner",
        "provides": "Seven gates and the approval record for each product release.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: POST /v1/domains/{domain_id}/releases",
        "code": "app/agents/release_gate_agent.py",
    },
    {
        "service": "observability",
        "owner_role": "platform_owner",
        "provides": "Query log, SLO attainment, latency and groundedness per domain.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: GET /v1/slo-report",
        "code": "app/agents/slo_agent.py",
    },
    {
        "service": "cost-allocation",
        "owner_role": "finops",
        "provides": "Direct cost per domain plus shared platform cost, allocated transparently.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: GET /v1/cost-allocation",
        "code": "app/agents/cost_allocation_agent.py",
    },
    {
        "service": "audit",
        "owner_role": "security_lead",
        "provides": "Append-only evidence: decisions, governance actions, releases and retirements.",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "control: GET /v1/audit/events",
        "code": "app/agents/audit_agent.py, app/audit/store.py",
    },
    {
        "service": "deployment",
        "owner_role": "platform_owner",
        "provides": "Docker Compose locally; Azure Container Apps, PostgreSQL Flexible Server and Azure OpenAI in production (Bicep, not validated here).",
        "consumers": ["store_ops", "supply_chain", "hr"],
        "endpoint": "docker compose up --build; deploy/azure/main.bicep",
        "code": "docker-compose.yml, deploy/azure/main.bicep",
    },
]


def catalogue() -> list[dict[str, object]]:
    return SERVICE_CATALOGUE
