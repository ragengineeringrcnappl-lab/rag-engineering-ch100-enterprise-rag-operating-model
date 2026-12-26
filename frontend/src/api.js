// Thin client for both services. Paths go through the nginx prefixes /api/control and /api/data.
const CONTROL = "/api/control";
const DATA = "/api/data";

async function call(base, path, { method = "GET", token, body } = {}) {
  const headers = { Accept: "application/json" };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(`${base}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
    return { ok: response.ok, status: response.status, data };
  } catch (error) {
    return { ok: false, status: 0, data: { detail: `network error: ${error.message}` } };
  }
}

export const detailOf = (res) => {
  const d = res?.data?.detail;
  if (!d) return res?.ok ? "" : `request failed (${res?.status})`;
  if (typeof d === "string") return d;
  return Array.isArray(d) ? d.map((x) => x.msg || x).join("; ") : JSON.stringify(d);
};

export const control = {
  login: (user_id) => call(CONTROL, "/v1/auth/login", { method: "POST", body: { user_id } }),
  identities: () => call(CONTROL, "/v1/identities"),
  catalogue: () => call(CONTROL, "/v1/catalogue"),
  raci: () => call(CONTROL, "/v1/raci"),
  tiers: () => call(CONTROL, "/v1/service-tiers"),
  lifecycle: () => call(CONTROL, "/v1/lifecycle"),
  domains: (token) => call(CONTROL, "/v1/domains", { token }),
  domain: (token, d) => call(CONTROL, `/v1/domains/${d}`, { token }),
  onboarding: (token, d) => call(CONTROL, `/v1/domains/${d}/onboarding`, { token }),
  registerDomain: (token, body) => call(CONTROL, "/v1/domains", { method: "POST", token, body }),
  lifecycleChange: (token, d, to_state, reason) => call(CONTROL, `/v1/domains/${d}/lifecycle`, { method: "POST", token, body: { to_state, reason } }),
  modelChange: (token, d, embedding_model, reason) => call(CONTROL, `/v1/domains/${d}/model-change`, { method: "POST", token, body: { embedding_model, reason } }),
  sources: (token, d) => call(CONTROL, `/v1/domains/${d}/sources`, { token }),
  registerSource: (token, d, body) => call(CONTROL, `/v1/domains/${d}/sources`, { method: "POST", token, body }),
  releases: (token, d) => call(CONTROL, `/v1/domains/${d}/releases`, { token }),
  submitRelease: (token, d, body) => call(CONTROL, `/v1/domains/${d}/releases`, { method: "POST", token, body }),
  approve: (token, id) => call(CONTROL, `/v1/releases/${id}/approvals`, { method: "POST", token, body: { note: "approved in the UI" } }),
  reject: (token, id, reason) => call(CONTROL, `/v1/releases/${id}/reject`, { method: "POST", token, body: { reason } }),
  slo: (token) => call(CONTROL, "/v1/slo-report", { token }),
  cost: (token) => call(CONTROL, "/v1/cost-allocation", { token }),
  incidents: (token) => call(CONTROL, "/v1/incidents", { token }),
  reportIncident: (token, body) => call(CONTROL, "/v1/incidents", { method: "POST", token, body }),
  retirement: (token, d) => call(CONTROL, `/v1/domains/${d}/retirement`, { token }),
  requestRetirement: (token, d, reason) => call(CONTROL, `/v1/domains/${d}/retirement/request`, { method: "POST", token, body: { reason } }),
  approveRetirement: (token, d) => call(CONTROL, `/v1/domains/${d}/retirement/approve`, { method: "POST", token }),
  executeRetirement: (token, d) => call(CONTROL, `/v1/domains/${d}/retirement/execute`, { method: "POST", token }),
  audit: (token) => call(CONTROL, "/v1/audit/events?limit=60", { token }),
  openapi: () => call(CONTROL, "/openapi.json"),
};

export const data = {
  query: (token, domain, question, classification, top_k = 4) =>
    call(DATA, `/v1/domains/${domain}/query`, { method: "POST", token, body: { question, classification, top_k } }),
  ingest: (token, d) => call(DATA, `/v1/domains/${d}/ingest`, { method: "POST", token }),
  evaluate: (token, d) => call(DATA, `/v1/domains/${d}/evaluations`, { method: "POST", token }),
  evaluation: (token, id) => call(DATA, `/v1/evaluations/${id}`, { token }),
  status: () => call(DATA, "/v1/status"),
  openapi: () => call(DATA, "/openapi.json"),
};
