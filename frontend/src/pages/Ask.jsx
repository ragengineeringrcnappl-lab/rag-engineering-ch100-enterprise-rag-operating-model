import React, { useState } from "react";
import { data, detailOf } from "../api.js";
import Pipeline from "../components/Pipeline.jsx";

const STEPS = [
  { key: "identity", label: "Identity", sub: "verify the signed token" },
  { key: "policy", label: "Policy decision", sub: "control plane signs allow or deny" },
  { key: "enforce", label: "Enforce", sub: "domain, subject, model and classification" },
  { key: "retrieve", label: "Retrieve", sub: "pgvector filtered by domain_id" },
  { key: "generate", label: "Generate", sub: "cited answer or refusal" },
  { key: "verify", label: "Verify", sub: "groundedness of each claim" },
  { key: "audit", label: "Audit", sub: "evidence row, no question text" },
];

const DOMAINS = [
  { id: "store_ops", label: "Store operations", examples: [
    "How do I process a return without a receipt?",
    "Who unlocks the safe at opening time?",
    "What should the nearest colleague do after a customer slips on a wet floor?",
  ] },
  { id: "supply_chain", label: "Supply chain", examples: [
    "How often must high-value SKUs be counted?",
    "Who approves a shipment exception when a carrier misses the window?",
  ] },
  { id: "hr", label: "HR knowledge", examples: [
    "How many days of annual leave do full-time employees receive?",
    "What pay band range applies to band 4 senior store roles?",
  ] },
  { id: "loyalty_pilot", label: "Loyalty pilot", examples: [
    "How many points do I need for a voucher?",
  ] },
];

const DENIAL = {
  CROSS_DOMAIN_DENIED: "This subject has no access to that product. The request was refused before any index was searched, and the denial is in the audit trail.",
  NOT_ENTITLED: "This subject is not entitled to that product.",
  CLASSIFICATION_NOT_PERMITTED: "This subject may not read content at that classification.",
  DOMAIN_RETIRED: "That product has been retired. Its data was exported, purged and verified.",
  DOMAIN_NOT_LIVE: "That product is not yet live for users.",
  GRANT_REVOKED: "The access grant for this subject has been revoked.",
};

function denialText(body, result) {
  if (!body) return detailOf(result) || "Refused by the decision service.";
  return DENIAL[body.reason_code] || `Refused (${body.reason_code}).`;
}

export default function Ask({ session }) {
  const [domain, setDomain] = useState("store_ops");
  const [question, setQuestion] = useState(DOMAINS[0].examples[0]);
  const [classification, setClassification] = useState("internal");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [stage, setStage] = useState(-1);
  const [probeTarget, setProbeTarget] = useState("hr");

  async function run(target, text, cls) {
    if (!session) return;
    setBusy(true);
    setResult(null);
    let i = 0;
    setStage(0);
    const timer = setInterval(() => { i = Math.min(i + 1, STEPS.length - 1); setStage(i); }, 240);
    const res = await data.query(session.access_token, target, text, cls);
    clearInterval(timer);
    setStage(STEPS.length);
    setResult({ ...res, domain: target, question: text });
    setBusy(false);
  }

  const current = DOMAINS.find((d) => d.id === domain);
  const body = result?.data;
  const denied = result && !result.ok;

  return (
    <section>
      <header className="page-head">
        <h1>Ask across domains</h1>
        <p>Each product answers only from its own corpus. Pick a product and ask. Then try a question from another product to see the cross-domain denial, which is recorded in the audit trail.</p>
      </header>

      <div className="product-tabs">
        {DOMAINS.map((d) => (
          <button key={d.id} className={`tab ${domain === d.id ? "active" : ""}`} onClick={() => { setDomain(d.id); setQuestion(d.examples[0]); setResult(null); setStage(-1); }}>
            {d.label}
          </button>
        ))}
      </div>

      <form className="card ask" onSubmit={(e) => { e.preventDefault(); run(domain, question, classification); }}>
        <div className="card-head"><h3>Product: {current.label} <span className="chip subtle">{domain}</span></h3></div>
        <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={1000} aria-label="question" />
        <div className="ask-row">
          <select value={classification} onChange={(e) => setClassification(e.target.value)} aria-label="classification">
            <option value="public">public</option>
            <option value="internal">internal</option>
            <option value="restricted">restricted (needs clearance)</option>
          </select>
          <button className="primary" disabled={busy || !session}>{busy ? "Checking…" : "Ask"}</button>
          {!session && <span className="muted small">Sign in with a synthetic identity (top right).</span>}
        </div>
        <div className="examples">
          {current.examples.map((ex) => (
            <button key={ex} type="button" className="example" onClick={() => setQuestion(ex)}>{ex}</button>
          ))}
        </div>
      </form>

      <div className="grid-2">
        <div className="card">
          <h3>Request path</h3>
          <Pipeline steps={STEPS} activeIndex={stage} failedIndex={denied ? 2 : -1} skipAfterFail />
        </div>
        <div className="card">
          <h3>Cross-domain probe</h3>
          <p className="muted small">The same question sent to another product. The subject holds no access there, so the decision is refused before any index is searched.</p>
          <div className="ask-row">
            <select value={probeTarget} onChange={(e) => setProbeTarget(e.target.value)} aria-label="probe target">
              {DOMAINS.filter((d) => d.id !== domain).map((d) => <option key={d.id} value={d.id}>{d.label} ({d.id})</option>)}
            </select>
            <button disabled={busy || !session} onClick={() => run(probeTarget, question, "internal")}>Send probe</button>
          </div>
        </div>
      </div>

      {result && (
        <div className={`card ${result.ok ? "answer" : "deny-card"} fade-in`}>
          <div className="card-head">
            <span className={`verdict ${result.ok ? "allow" : "deny"}`}>{result.ok ? "ALLOWED" : "DENIED"}</span>
            {!result.ok && <span className="reason">{body?.reason_code || (result.status === 0 ? "network error" : "")}</span>}
          </div>
          <p className="muted small">Domain {result.domain} · question “{result.question}”</p>
          {result.ok && body?.refused && <p className="answer-text">I cannot find this in the sources you can access for this product. The service refuses rather than guesses.</p>}
          {result.ok && body?.answer && <p className="answer-text">{body.answer}</p>}
          {!result.ok && <p className="answer-text">{denialText(body, result)}</p>}
          {body?.citations?.length > 0 && (
            <ul className="citations">
              {body.citations.map((c) => (
                <li key={`${c.doc_id}-${c.chunk_index}`}>
                  <span className="chip">{c.classification}</span>
                  <div>
                    <div className="cite-title">{c.title}</div>
                    <div className="mono small muted">{c.source_id} · score {c.score}</div>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {body && (
            <dl>
              <dt>decision id</dt><dd className="mono">{body.decision_id || "none"}</dd>
              <dt>policy</dt><dd>{body.policy_version || "none"}</dd>
              <dt>index</dt><dd className="mono">{body.index_version || "none"}</dd>
              <dt>groundedness</dt><dd>{typeof body.groundedness === "number" ? body.groundedness.toFixed(2) : "n/a"}</dd>
              <dt>latency</dt><dd>{body.latency_ms} ms</dd>
            </dl>
          )}
        </div>
      )}
    </section>
  );
}
