# Chapter 100: Enterprise RAG Operating Model

A governed platform that runs several domain knowledge products (store operations, supply chain, HR) and a loyalty
pilot on one shared stack. Each product has its own corpus, owners, evaluation set, budget and cost centre. The
platform decides who may ask what, gates every release, reports service levels and costs, and retires a domain with
deletion evidence.

**All data is synthetic.** Documents, people, identities and costs are invented for teaching.

## Quick start

```bash
cp .env.example .env            # optional; defaults run offline
docker compose up --build        # postgres, migrate, control, data, bootstrap, frontend
```

| What | URL / port |
| --- | --- |
| UI (React, nginx) | http://localhost:8209 |
| Control plane API and Swagger | http://localhost:8118/docs |
| Data plane API and Swagger | http://localhost:8119/docs |
| PostgreSQL 17 + pgvector (host) | localhost:5449 |

`bootstrap` is a one-shot service. It onboards store_ops, supply_chain and hr through the public APIs (sources,
grants, ingestion, evaluation, the seven release gates, RACI approvals) and registers loyalty_pilot as a pilot.
It is idempotent. Sign in from the top bar with a synthetic identity, for example `store-lee` (store manager) or
`plat-kim` (platform owner).

To start clean: `docker compose down -v` then `docker compose up --build`.

## Architecture

- **Control plane** (`backend/app/control_plane/`, port 8118): service catalogue, domain registration and lifecycle,
  source owners and grants, signed policy decisions, release submission and maker-checker approvals, RACI, service
  tiers, SLO report, cost allocation, incidents, retirement. It never reads documents.
- **Data plane** (`backend/app/data_plane/`, port 8119): the query workflow in LangGraph
  (`backend/app/workflows/query_graph.py`): identity, policy, enforce, retrieve (cache or generate), verify, audit.
  Ingestion and the evaluation runner also live here. A denial at any step goes straight to audit.
- **Storage**: PostgreSQL 17 with pgvector. Schemas `control`, `data` and `audit` (append-only, enforced by a trigger).
  Chunks are `vector(1536)` with an HNSW cosine index. One index is shared by all domains; every query carries a
  mandatory `domain_id` filter (see ADR-001).
- **UI** (`frontend/`): React 18 and Vite, plain CSS, served by nginx, which proxies `/api/control/` and
  `/api/data/`.
- **Agents**: one file per agent in `backend/app/agents/` (for example `policy_agent.py`,
  `enforcement_agent.py`, `retrieval_agent.py`, `citation_verifier_agent.py`, `release_gate_agent.py`,
  `raci_agent.py`, `retirement_agent.py`, `cost_allocation_agent.py`).

Architecture decision: `docs/adr/ADR-001-governed-shared-platform.md`.

## Screenshots

Captured from the running UI with `scripts/take_screenshots.py`.

### Ask across domains: an allowed, cited answer
![Allowed answer](docs/screenshots/01-ask-allowed.png)

### Cross-domain probe: refused before any index is searched
![Cross-domain denial](docs/screenshots/02-ask-cross-domain-denied.png)

### Domains and lifecycle
![Domains and lifecycle](docs/screenshots/03-domains-lifecycle.png)

### Sources and owners
![Sources and owners](docs/screenshots/04-sources-owners.png)

### Release gates: seven gates and approvals
![Release gates](docs/screenshots/05-release-gates.png)

### SLOs and cost allocation
![SLOs and cost](docs/screenshots/06-slos-cost.png)

### Retirement with deletion evidence
![Retirement](docs/screenshots/07-retirement.png)

### Governance, RACI and service catalogue
![Governance and RACI](docs/screenshots/08-governance-raci.png)

### Audit trail
![Audit trail](docs/screenshots/09-audit-trail.png)

### API reference
![API reference](docs/screenshots/10-api-reference.png)

### Knowledge Base: About this Project
![About](docs/screenshots/11-kb-about.png)

### Knowledge Base: Term Glossary
![Glossary](docs/screenshots/12-kb-glossary.png)

### Knowledge Base: Tools and Frameworks
![Tools](docs/screenshots/13-kb-tools.png)

### Knowledge Base: Explain the Code
![Explain the code](docs/screenshots/14-kb-code.png)

### Check My Understanding
![Check my understanding](docs/screenshots/15-check-understanding.png)

## Tests

Unit tests run without containers (116 tests, covering the PRD acceptance criteria with normal, boundary, negative
and recovery cases):

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

Live tests hit the running stack and are skipped unless `LIVE_STACK=1` (26 tests). They include the retirement drill
on loyalty_pilot, and they download the export and check its SHA-256. Run them with the stack up:

```bash
LIVE_STACK=1 CONTROL_PLANE_URL=http://localhost:8118 DATA_PLANE_URL=http://localhost:8119 pytest -q tests/test_live_stack.py
```

The `tests` service in compose runs the same suite inside the backend image: `docker compose --profile test run --rm tests`.

Evaluation numbers and their limits: `docs/evaluation-report.md`.

## API

Each service publishes OpenAPI. The UI's API reference page renders the live specs.

- Control (8118): `POST /v1/auth/login`, `GET /v1/catalogue`, `GET /v1/raci`, `GET /v1/service-tiers`,
  `GET /v1/lifecycle`, `POST|GET /v1/domains`, `GET /v1/domains/{id}`, `POST /v1/domains/{id}/lifecycle`,
  `POST /v1/domains/{id}/model-change`, `GET /v1/domains/{id}/onboarding`, `POST|GET /v1/domains/{id}/sources`,
  `POST /v1/domains/{id}/grants`, `POST /v1/domains/{id}/grants/{subject}/revoke`, `POST /v1/decisions`,
  `POST|GET /v1/domains/{id}/releases`, `GET /v1/releases/{id}`, `POST /v1/releases/{id}/approvals`,
  `POST /v1/releases/{id}/reject`, `GET /v1/slo-report`,
  `GET /v1/cost-allocation`, `POST|GET /v1/incidents`, retirement request, approve, execute and export under
  `/v1/domains/{id}/retirement`, `GET /v1/audit/events`, `GET /v1/identities` (demo identities).
- Data (8119): `POST /v1/domains/{id}/query`, `POST /v1/domains/{id}/ingest`, `POST /v1/domains/{id}/documents`,
  `GET /v1/domains/{id}/documents`, `POST /v1/domains/{id}/evaluations`, `GET /v1/evaluations/{run_id}`,
  `GET /v1/status`.

Internal endpoints (service-to-service, for example `/internal/...`) are hidden from the public API reference.

## Knowledge Base (in the UI)

- **About this Project**: the problem, the three layers, the shared-index decision, how a domain goes live, and the
  limitations.
- **Term Glossary**: the terms used in the chapter.
- **Tools & Frameworks**: each technology, its role, why it was chosen, and where it lives in the code.
- **Explain the Code**: one question followed through the files in the order it runs.
- **Check My Understanding** (last item in the left menu): at least seven multiple-choice questions for each of
  the four topics, with feedback after each answer.

## Limitations

- **Synthetic data only.** The corpus, identities, costs and evaluation sets are invented and small.
- **Offline embeddings are lexical.** Local runs use a 1536-dimension hashing model with a lexical gate. Retrieval
  quality with a semantic model (Azure text-embedding-3-large) was not measured.
- **Azure is not deployed or validated.** `deploy/azure/main.bicep` is a sketch. It has not been compiled or
  deployed. Run `az bicep build --file deploy/azure/main.bicep` before use. The nginx upstream names in
  `frontend/nginx.conf` are Compose service names and would need changing for Container Apps.
- **Identity is a demo.** Tokens are HMAC-signed with demo identities and a demo login. Production needs an OIDC
  provider (for example Microsoft Entra ID). The demo login is disabled when `ENVIRONMENT=production`.
- **The RACI and the FinOps approval** are the PRD's proposal, plus one approver added in this build. An
  organisation must confirm them.
- **Costs are estimates** from fixture inputs, not invoices. Onboarding time in bootstrap is seconds, not a real
  business lead time.
- **Retirement drill** on loyalty_pilot is one-shot per volume. A second run checks the existing evidence rather
  than retiring again.
- **Single shared index and control plane** are single points of failure. The data plane fails closed (503) when the
  control plane is unreachable.
- **The query log stores no question text**, only a hash. Answers are not stored in the audit trail.
- **Evaluation sets are small** (6 answerable and 2 unanswerable questions per domain). The numbers show that the
  chosen questions were answered, not that the assistant is accurate in general.

## Layout

```
backend/app/            FastAPI services, agents, LangGraph workflow, schema, fixtures loader
backend/data/fixtures/  synthetic identities, domains, corpus, evaluation sets
backend/tests/          unit tests and live tests (LIVE_STACK=1)
frontend/               React UI, nginx config, Dockerfile
scripts/                take_screenshots.py (Playwright)
docs/                   ADR, evaluation report, screenshots
deploy/azure/           Bicep sketch (not validated)
```
