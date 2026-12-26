// Knowledge Base content for Chapter 100. Synthetic data only.

export const ABOUT = [
  {
    title: "What problem this solves",
    body: [
      "A retail company wants several AI knowledge assistants: one for store operations, one for supply chain and one for HR. Each assistant must answer only from its own documents, and each team must be able to see who owns what, what passed review and what it costs.",
      "Chapters 91 to 99 built single assistants. This chapter builds the operating model that lets many of them run on one platform without becoming a pile of unmanaged copies.",
    ],
  },
  {
    title: "The three layers",
    body: [
      "The governance layer (control plane, port 8118) holds the service catalogue, domain registration, source owners, release gates, the RACI, service tiers, SLO reports, cost allocation and retirement. It never reads documents.",
      "The query layer (data plane, port 8119) answers questions. Every request passes a signed policy decision, an enforcement check that binds the domain and the embedding model, retrieval filtered by domain_id, a grounded answer and an audit row.",
      "The experience layer (this UI, port 8209) calls both services through nginx. Postgres with pgvector runs on host port 5449.",
    ],
  },
  {
    title: "Why one shared index with a mandatory filter",
    body: [
      "A single HNSW index over all chunks, with domain_id as a required filter in every query, is simpler to operate than one index per domain. Partial per-domain indexes were rejected because a new domain would need index DDL during onboarding. The filter is the tenant boundary, so it is tested with cross-domain probes at every release.",
    ],
  },
  {
    title: "How a domain goes live",
    body: [
      "A domain is registered with named owners, a cohort size and a budget. The platform assigns a service tier. Sources are registered with owners, classification, refresh SLO, retention and deletion contract. The team runs the evaluation set, submits a release, and seven gates plus the required approvals must pass before production. The bootstrap script does this for three products through the public APIs, so you can see every step in the audit trail.",
    ],
  },
  {
    title: "What is synthetic, and what is not verified",
    body: [
      "All documents, people, identities and costs are invented. The embedding model runs offline (a lexical hashing model), so retrieval quality is lower than a semantic model and a lexical gate keeps weak matches out. The Azure Bicep template is written but not deployed or validated in this build. Read the README for the full list of limitations.",
    ],
  },
];

export const GLOSSARY = [
  { term: "Domain product", def: "A knowledge assistant with its own corpus, owners, evaluation set, budget and cost centre. Example: store_ops." },
  { term: "Domain id", def: "The short name that is the tenant boundary. Every query, index lookup, grant and audit row carries it." },
  { term: "Service tier", def: "development, standard_production or critical_production. High risk or a cohort of 5,000 or more gets critical_production, which has tighter SLOs and approvals." },
  { term: "Release gate", def: "One of seven checks a release must pass: source quality, access control, evaluation, security, SLO, cost and operational readiness." },
  { term: "RACI", def: "Responsible, Accountable, Consulted, Informed. It says which role does the work, which role signs for it, and who is told." },
  { term: "Policy decision", def: "A signed envelope from the control plane that says allow or deny for one subject, one domain and one classification, with the model and index it applies to." },
  { term: "Cross-domain denial", def: "A refusal because the subject has no access to the requested domain. It is decided before any index is searched." },
  { term: "Grounded answer", def: "An answer where each claim is supported by a cited passage. The verifier scores the share of supported claims as groundedness." },
  { term: "Refusal", def: "The service answers that it cannot find the answer in the sources the caller may read. A refusal is correct when no authorised passage supports an answer." },
  { term: "pgvector", def: "A Postgres extension that stores vectors and searches them. This project uses vector(1536) with an HNSW index using cosine distance." },
  { term: "HNSW", def: "Hierarchical Navigable Small World, an approximate nearest-neighbour index. It trades a little recall for speed." },
  { term: "Chunk", def: "A piece of a document, typically a few hundred tokens, that is embedded and retrieved on its own." },
  { term: "Embedding model drift", def: "The query uses a different embedding model from the one the index was built with. The enforcement agent blocks this as MODEL_INDEX_DRIFT." },
  { term: "Corpus version and index version", def: "Hashes that identify exactly which documents and which index a release was tested against." },
  { term: "Audit event", def: "An append-only row that records a decision or query. It holds a hash of the question, never the text." },
  { term: "Cost allocation", def: "Splitting the shared platform cost among domains in integer cents, in proportion to queries, so that the allocations add up to the pool." },
  { term: "Retirement with deletion evidence", def: "Exporting a domain's data, revoking grants, purging the data, verifying zero counts and recording a SHA-256 hash of the export as evidence." },
  { term: "LangGraph", def: "A library for building the query as a graph of steps with shared state. Here, a denial at any step goes straight to the audit step." },
  { term: "Maker-checker", def: "The rule that the person who submits a release cannot also approve it." },
];

export const TOOLS = [
  { name: "FastAPI and Pydantic v2", role: "The HTTP APIs and request validation for both services.", why: "Typed request models become the OpenAPI pages, which the UI and the tests both use.", where: "backend/app/control_plane/api.py, backend/app/data_plane/api.py, backend/app/models.py" },
  { name: "PostgreSQL 17 with pgvector", role: "Stores the governance tables, the audit log and the chunk vectors.", why: "One database with transactions for governance, and vector search next to the filters, so the domain filter and the vector search run in one query.", where: "backend/app/db/schema.sql (vector(1536), HNSW index), docker-compose.yml service postgres" },
  { name: "psycopg 3 and psycopg_pool", role: "Database driver and connection pool.", why: "Pooled connections for the async data plane and the sync control plane.", where: "backend/app/runtime.py, backend/app/control_plane/store.py" },
  { name: "LangGraph", role: "Runs the query as a state graph: identity, policy, enforce, retrieve, generate, verify, audit.", why: "The denial path is explicit, so a refusal cannot skip the audit step.", where: "backend/app/workflows/query_graph.py" },
  { name: "LangChain text splitter and Embeddings interface", role: "RecursiveCharacterTextSplitter chunks documents. The Embeddings base class lets the offline and Azure models share one interface.", why: "Standard, tested chunking, and a swap point for the embedding model behind a feature flag.", where: "backend/app/ingestion/chunking.py, backend/app/llm/embeddings.py" },
  { name: "Azure OpenAI (optional)", role: "text-embedding-3-large at 1536 dimensions and a chat model, enabled by feature flags.", why: "Semantic retrieval for production. It is off by default because this build runs offline.", where: "backend/app/llm/embeddings.py, backend/app/llm/answerer.py, backend/app/feature_flags.py" },
  { name: "HMAC-SHA256 signing", role: "Signs identity tokens and policy decisions with a key id.", why: "Lets the data plane check a decision without trusting the caller. Stands in for OIDC in this demo.", where: "backend/app/security/tokens.py, backend/app/security/envelope.py" },
  { name: "React 18 and Vite", role: "The single-page UI, built inside Docker.", why: "Small, fast build and no chart library, so the screenshots are reproducible.", where: "frontend/src/App.jsx, frontend/vite.config.js, frontend/Dockerfile" },
  { name: "nginx", role: "Serves the UI and proxies /api/control/ and /api/data/.", why: "One origin for the browser, so no CORS configuration is needed.", where: "frontend/nginx.conf" },
  { name: "Docker Compose", role: "Runs the whole stack from one file, with a one-shot migrate and bootstrap.", why: "Reproducible on a laptop, and the same images can move to Azure Container Apps.", where: "docker-compose.yml, backend/Dockerfile" },
  { name: "pytest", role: "Unit tests run without containers. Live tests run against the running stack when LIVE_STACK=1.", why: "The live tests check the real endpoints, and the OpenAPI rules catch documentation gaps.", where: "backend/tests/" },
  { name: "Playwright", role: "Takes the screenshots in docs/screenshots by driving the running UI.", why: "The screenshots come from the real app, not from mock-ups.", where: "scripts/take_screenshots.py" },
];

export const CODE_GUIDE = [
  { file: "frontend/src/pages/Ask.jsx", what: "The user picks a product and asks. The page calls data.query() in api.js and animates the pipeline while the request runs." },
  { file: "frontend/nginx.conf", what: "The browser calls /api/data/... on port 8209. nginx forwards it to the data-plane container, so the browser sees one origin." },
  { file: "backend/app/data_plane/api.py", what: "POST /v1/domains/{domain_id}/query checks the bearer token, builds the initial state and runs the LangGraph workflow." },
  { file: "backend/app/workflows/query_graph.py", what: "Builds the graph: identity, policy, enforce, retrieve, then generate or cache, verify and audit. Any denial jumps straight to audit." },
  { file: "backend/app/agents/identity_agent.py", what: "Verifies the HMAC token with security/tokens.py and returns the claims. A bad or expired token ends the request here." },
  { file: "backend/app/agents/policy_agent.py", what: "Asks the control plane for a signed decision through control_plane_client.py. The control plane runs evaluate_access(), which applies the entitlement, lifecycle, grant and classification rules." },
  { file: "backend/app/agents/enforcement_agent.py", what: "Checks the envelope signature, the subject, the domain and the embedding model. A mismatch is refused, for example CROSS_DOMAIN_DENIED or MODEL_INDEX_DRIFT." },
  { file: "backend/app/agents/retrieval_agent.py", what: "Searches chunks with SQL that always filters on domain_id, classification and embedding model. For offline embeddings it applies the lexical gate. The answer cache is checked here too." },
  { file: "backend/app/agents/generation_agent.py", what: "Writes the cited answer with the answerer in llm/answerer.py, or the refusal text when no passage is authorised." },
  { file: "backend/app/agents/citation_verifier_agent.py", what: "Scores groundedness: the share of claims that the cited passage supports." },
  { file: "backend/app/agents/audit_agent.py", what: "Writes one audit.events row and one data.query_log row. Only the SHA-256 of the question is stored." },
  { file: "frontend/src/pages/Ask.jsx (again)", what: "The response is shown as ALLOWED with citations, or DENIED with the reason code, and the decision id links it to the audit row." },
];

export const QUIZZES = {
  about: [
    { question: "Why does one HNSW index with a mandatory domain_id filter replace one index per domain?", options: ["It makes the vectors smaller", "A new domain needs no index DDL during onboarding", "Postgres cannot store more than one index", "It removes the need for embeddings"], answer: 1, explain: "Onboarding a new domain then needs only rows, not new index objects. The filter, not the index layout, is the tenant boundary, and it is tested by cross-domain probes." },
    { question: "Which layer never reads documents?", options: ["The data plane", "The control plane", "The nginx proxy", "The evaluation runner"], answer: 1, explain: "The control plane holds governance and signs decisions. Retrieval and generation happen only in the data plane." },
    { question: "How many release gates must pass before a release can go live?", options: ["Three", "Five", "Seven", "Ten"], answer: 2, explain: "The seven gates are source quality, access control, evaluation, security, SLO, cost and operational readiness." },
    { question: "What does the bootstrap script do for the three products?", options: ["It copies production data from another company", "It onboards them through the public APIs, including release gates and approvals", "It writes directly into the database tables", "It deletes the pilot"], answer: 1, explain: "Bootstrap uses the same public APIs as a team would, so each step lands in the audit trail." },
    { question: "Which port serves the UI in this project?", options: ["8118", "8119", "8209", "5449"], answer: 2, explain: "8209 is the UI. 8118 is the control plane, 8119 the data plane and 5449 is Postgres on the host." },
    { question: "Why is the offline embedding model paired with a lexical gate?", options: ["It is faster than the Azure model", "Its scores for unrelated passages overlap with weak matches, so the gate keeps only passages sharing a content word", "It removes citations", "It is required by Azure"], answer: 1, explain: "The hashing model gives unrelated passages scores close to real matches. The lexical gate stops those from being cited." },
    { question: "What happens to a query from a subject with no access to the domain?", options: ["It is answered from the public corpus", "It is refused before any index is searched, and an audit row is written", "It is answered with the wrong domain's documents", "It is queued for a human"], answer: 1, explain: "The denial short-circuits the graph to the audit step, so no retrieval occurs." },
    { question: "Which statement about the Azure Bicep template is correct for this build?", options: ["It has been deployed to a subscription", "It is written but not deployed or validated here", "It replaces the Docker Compose file", "It is required to run the UI"], answer: 1, explain: "The README states that the template is not validated unless az bicep build is run." },
  ],
  glossary: [
    { question: "What does RACI stand for?", options: ["Risk, Action, Control, Input", "Responsible, Accountable, Consulted, Informed", "Release, Audit, Cost, Index", "Review, Approve, Commit, Install"], answer: 1, explain: "RACI names who does the work, who signs for it, who is consulted and who is told." },
    { question: "What is a domain id?", options: ["A license number", "The short tenant boundary used on every query and audit row", "The database password", "A random UUID"], answer: 1, explain: "The domain id filters retrieval, grants and audit, so it is the tenant boundary." },
    { question: "Which tier does a high-risk domain receive?", options: ["development", "standard_production", "critical_production", "pilot"], answer: 2, explain: "High risk, or a cohort of 5,000 or more, gets critical_production." },
    { question: "What does groundedness measure?", options: ["How fast the answer arrives", "The share of answer claims supported by a cited passage", "The number of documents ingested", "The cost per query"], answer: 1, explain: "The verifier checks each claim against its citation and reports the supported share." },
    { question: "What is embedding model drift?", options: ["Slow query latency", "Querying an index built with a different embedding model", "Ingesting more documents", "A change to the UI theme"], answer: 1, explain: "Vectors from different models are not comparable. The enforcement agent blocks the query as MODEL_INDEX_DRIFT." },
    { question: "What does the audit table store for a question?", options: ["The full question text", "A SHA-256 hash of the question", "The answer", "Nothing"], answer: 1, explain: "Only the hash is stored, so the audit trail proves what was asked without keeping the text." },
    { question: "What is maker-checker?", options: ["A tool that writes documents", "The rule that the submitter of a release cannot also approve it", "A backup procedure", "A type of embedding"], answer: 1, explain: "Separating submit and approve is a control: one person cannot ship their own change alone." },
    { question: "What does retirement evidence include?", options: ["A marketing summary", "A SHA-256 hash of the export file and zero counts after the purge", "The list of users who liked the answers", "A screenshot only"], answer: 1, explain: "The evidence hash ties the export to the retirement, and the verified zero counts show the purge happened." },
  ],
  tools: [
    { question: "Why is pgvector used alongside the governance tables in one Postgres instance?", options: ["It cannot run any other database", "Domain filters and vector search run in one query, with transactions", "It is required by React", "It replaces nginx"], answer: 1, explain: "The filter and the vector search run together, so a domain's documents are selected in the same statement." },
    { question: "What is LangGraph used for in the query path?", options: ["Styling the UI", "Running the query as a state graph where denial goes straight to audit", "Building the Docker image", "Generating screenshots"], answer: 1, explain: "The graph makes the order of steps explicit and lets a denial skip retrieval." },
    { question: "Why does nginx proxy /api/control/ and /api/data/?", options: ["To block the browser", "So the browser talks to one origin and needs no CORS setup", "To compress images", "To run the database"], answer: 1, explain: "One origin keeps the browser simple and the services private behind the proxy." },
    { question: "What does the RecursiveCharacterTextSplitter do here?", options: ["Ranks answers", "Splits documents into chunks for embedding", "Signs decisions", "Sends email"], answer: 1, explain: "It is the LangChain splitter used by the ingestion pipeline before embedding." },
    { question: "Which feature flag controls the Azure embedding model?", options: ["answer_cache_enabled", "azure_embeddings_enabled", "release_gates_enforced", "debug_mode"], answer: 1, explain: "azure_embeddings_enabled switches the embedding model. The answer cache flag is separate, and release gates are always enforced." },
    { question: "Why is Playwright used for the screenshots?", options: ["It replaces the database", "It drives the running UI so the images come from the real app", "It signs tokens", "It deploys to Azure"], answer: 1, explain: "The screenshots show the live pages, which keeps the README honest about what the UI does." },
    { question: "What does HMAC-SHA256 signing protect in this design?", options: ["The color scheme", "The integrity of identity tokens and policy decisions", "The database size", "The screenshots"], answer: 1, explain: "A signed decision cannot be altered without the key, so the data plane can trust it." },
    { question: "What is the role of Docker Compose here?", options: ["It trains the embedding model", "It runs the whole stack from one file with migrate and bootstrap steps", "It writes the RACI", "It hosts the PDFs"], answer: 1, explain: "Compose starts Postgres, runs the migrations, starts both services, runs bootstrap and serves the UI." },
  ],
  code: [
    { question: "Which file would you read first to see the order of the query steps?", options: ["frontend/src/App.jsx", "backend/app/workflows/query_graph.py", "docker-compose.yml", "backend/app/bootstrap.py"], answer: 1, explain: "query_graph.py defines the nodes and the edges, including the short-circuit to audit." },
    { question: "What does policy_agent.py return?", options: ["A rendered page", "A pure allow or deny decision with a reason code", "An embedding vector", "A PDF"], answer: 1, explain: "The policy agent is a pure function, which makes it easy to unit test without a database." },
    { question: "Where is the retrieval query filtered by domain?", options: ["In the frontend", "In retrieval_agent.py, in the SQL", "In nginx", "In the Dockerfile"], answer: 1, explain: "The SQL in retrieval_agent.py always includes domain_id, so no other domain's chunk can be returned." },
    { question: "What does citation_verifier_agent.py score?", options: ["Latency", "Groundedness of each claim", "Cost", "Ingestion speed"], answer: 1, explain: "It splits the answer into claims at citation markers and checks each one." },
    { question: "How many checks does release_gate_agent.py evaluate?", options: ["Four", "Five", "Seven", "Nine"], answer: 2, explain: "The seven gates are returned as a list, each with a pass or fail and a detail." },
    { question: "What does the control plane do when the data plane sends an unauthorised or failed call?", options: ["It returns the data anyway", "The client fails closed with a 503", "It retries forever", "It logs the user out of the UI"], answer: 1, explain: "A 401 or 5xx from the control plane raises ControlPlaneUnavailable, so the query is refused." },
    { question: "Which file holds the append-only audit trigger and the vector index?", options: ["backend/app/db/schema.sql", "frontend/src/styles.css", "scripts/take_screenshots.py", "backend/Dockerfile"], answer: 0, explain: "schema.sql defines the audit trigger, the tables and the HNSW index on vector(1536)." },
    { question: "Why does cost_allocation_agent.py use integer cents?", options: ["Floats are not allowed in Python", "So the allocations add up exactly to the shared pool", "Cents are faster to display", "It is required by React"], answer: 1, explain: "Integer arithmetic makes the split reconcile exactly, with no rounding drift." },
  ],
};
