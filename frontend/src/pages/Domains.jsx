import React, { useEffect, useState } from "react";
import { control, detailOf } from "../api.js";
import Pipeline from "../components/Pipeline.jsx";

const EMPTY = { domain_id: "", name: "", business_owner: "", technical_owner: "Platform Engineering", data_steward: "", risk_tier: "low", cohort_size: 1000, cost_centre: "", monthly_budget_usd: 300, embedding_model: "local-hash-1536" };

export default function Domains({ session }) {
  const token = session?.access_token;
  const [domains, setDomains] = useState([]);
  const [selected, setSelected] = useState("store_ops");
  const [detail, setDetail] = useState(null);
  const [onboarding, setOnboarding] = useState(null);
  const [form, setForm] = useState(EMPTY);
  const [msg, setMsg] = useState("");
  const [lifecycle, setLifecycle] = useState(null);
  const [toState, setToState] = useState("production");
  const [reason, setReason] = useState("");
  const [model, setModel] = useState("");

  async function refresh() {
    if (!token) return;
    const list = await control.domains(token);
    if (list.ok) setDomains(list.data);
    const d = await control.domain(token, selected);
    if (d.ok) setDetail(d.data);
    const o = await control.onboarding(token, selected);
    if (o.ok) setOnboarding(o.data);
  }
  useEffect(() => { control.lifecycle().then((r) => r.ok && setLifecycle(r.data)); }, []);
  useEffect(() => { refresh(); }, [token, selected]); // eslint-disable-line react-hooks/exhaustive-deps

  async function register(e) {
    e.preventDefault();
    const res = await control.registerDomain(token, { ...form, cohort_size: Number(form.cohort_size), monthly_budget_usd: Number(form.monthly_budget_usd) });
    setMsg(res.ok ? `Registered ${res.data.domain_id} at ${res.data.service_tier}.` : detailOf(res));
    if (res.ok) { setSelected(res.data.domain_id); refresh(); }
  }

  async function changeState(e) {
    e.preventDefault();
    const res = await control.lifecycleChange(token, selected, toState, reason);
    setMsg(res.ok ? `${selected} is now ${res.data.lifecycle_state}.` : detailOf(res));
    setReason("");
    refresh();
  }

  async function changeModel(e) {
    e.preventDefault();
    const res = await control.modelChange(token, selected, model, "model change from the UI");
    setMsg(res.ok ? `Model change recorded; ${selected} now runs ${res.data.embedding_model}.` : detailOf(res));
    refresh();
  }

  return (
    <section>
      <header className="page-head">
        <h1>Domains and lifecycle</h1>
        <p>A domain product is registered with named owners, a cohort size and a budget. The platform assigns a service tier from the risk and the cohort. Moving a domain to production needs the release gates and approvals.</p>
      </header>
      {!token && <div className="card warn-box">Sign in to manage domains.</div>}
      {msg && <div className="card notice">{msg}</div>}

      <div className="product-tabs">
        {domains.map((d) => (
          <button key={d.domain_id} className={`tab ${selected === d.domain_id ? "active" : ""}`} onClick={() => setSelected(d.domain_id)}>
            {d.name} <span className={`state ${d.lifecycle_state}`}>{d.lifecycle_state}</span>
          </button>
        ))}
      </div>

      {detail && (
        <div className="grid-2">
          <div className="card">
            <h3>{detail.name} <span className="chip subtle">{detail.domain_id}</span></h3>
            <dl>
              <dt>Business owner</dt><dd>{detail.business_owner}</dd>
              <dt>Technical owner</dt><dd>{detail.technical_owner}</dd>
              <dt>Data steward</dt><dd>{detail.data_steward}</dd>
              <dt>On call</dt><dd>{detail.on_call_owner || "not set"}</dd>
              <dt>Service tier</dt><dd>{detail.service_tier}</dd>
              <dt>Risk tier</dt><dd>{detail.risk_tier}</dd>
              <dt>Cohort</dt><dd>{detail.cohort_size}</dd>
              <dt>Cost centre</dt><dd>{detail.cost_centre}</dd>
              <dt>Embedding model</dt><dd className="mono">{detail.embedding_model} (released {detail.released_embedding_model})</dd>
              <dt>Corpus / index</dt><dd className="mono small">{detail.corpus_version} / {detail.index_version}</dd>
            </dl>
          </div>
          <div className="card">
            <h3>Onboarding stages</h3>
            {onboarding?.stages && (
              <Pipeline steps={onboarding.stages.map((s) => ({ key: s.key, label: s.label, sub: `${s.owner} · ${s.gate} · ${s.status}` }))} activeIndex={onboarding.stages.findIndex((s) => s.status !== "done")} />
            )}
          </div>
        </div>
      )}

      <div className="grid-2">
        <form className="card" onSubmit={changeState}>
          <h3>Change lifecycle state</h3>
          <p className="muted small">Current: {detail?.lifecycle_state}. Production and retirement pass through controlled transitions and are recorded in the lifecycle history.</p>
          <div className="ask-row">
            <select value={toState} onChange={(e) => setToState(e.target.value)} aria-label="target state">
              {(lifecycle?.states || []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="reason (min 3 characters)" aria-label="reason" />
            <button className="primary" disabled={!token || reason.length < 3}>Apply</button>
          </div>
        </form>
        <form className="card" onSubmit={changeModel}>
          <h3>Change embedding model</h3>
          <p className="muted small">A model change re-indexes the corpus. Rollback restores the released model. Offline builds use <span className="mono">local-hash-1536</span>; Azure uses <span className="mono">text-embedding-3-large</span> at 1536 dimensions.</p>
          <div className="ask-row">
            <input value={model} onChange={(e) => setModel(e.target.value)} placeholder="embedding model id" aria-label="embedding model" />
            <button disabled={!token || model.length < 3}>Record change</button>
          </div>
        </form>
      </div>

      <form className="card" onSubmit={register}>
        <h3>Register a domain product</h3>
        <p className="muted small">The domain id is the tenant boundary: it filters every query, every index lookup and every audit row.</p>
        <div className="form-grid">
          {Object.keys(EMPTY).map((k) => (
            <label key={k}>
              <span>{k.replace(/_/g, " ")}</span>
              {k === "risk_tier" ? (
                <select value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                  {["low", "medium", "high"].map((v) => <option key={v}>{v}</option>)}
                </select>
              ) : (
                <input value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
              )}
            </label>
          ))}
        </div>
        <div className="ask-row"><button className="primary" disabled={!token}>Register domain</button></div>
      </form>

      <div className="card">
        <h3>Lifecycle states</h3>
        <div className="chips">{(lifecycle?.states || []).map((s) => <span key={s} className={`state ${s}`}>{s}</span>)}</div>
        {detail?.lifecycle_history && (
          <table className="table"><thead><tr><th>When</th><th>From</th><th>To</th><th>By</th><th>Reason</th></tr></thead>
            <tbody>{detail.lifecycle_history.map((h, i) => <tr key={i}><td>{String(h.event_time).slice(0, 19)}</td><td>{h.from_state}</td><td>{h.to_state}</td><td>{h.actor}</td><td>{h.reason}</td></tr>)}</tbody></table>
        )}
      </div>
    </section>
  );
}
