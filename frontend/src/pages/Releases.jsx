import React, { useEffect, useState } from "react";
import { control, data, detailOf } from "../api.js";
import Pipeline from "../components/Pipeline.jsx";

const GATES = ["source_quality", "access_control", "evaluation", "security", "slo", "cost", "operational_readiness"];

export default function Releases({ session }) {
  const token = session?.access_token;
  const [domain, setDomain] = useState("store_ops");
  const [domainRow, setDomainRow] = useState(null);
  const [releases, setReleases] = useState([]);
  const [evalRun, setEvalRun] = useState(null);
  const [msg, setMsg] = useState("");
  const [form, setForm] = useState({ product_version: "1.1.0", estimated_monthly_usd: 200, reviewed_by: "Fiona Dunn (FinOps)", on_call_owner: "Nia Gordon", dashboards_url: "http://localhost:8209/#slo", rollback_plan: "Re-activate the previous release and revoke the new index version." });

  async function refresh() {
    if (!token) return;
    const d = await control.domain(token, domain);
    if (d.ok) setDomainRow(d.data);
    const r = await control.releases(token, domain);
    if (r.ok) setReleases(r.data);
  }
  useEffect(() => { refresh(); setEvalRun(null); }, [token, domain]); // eslint-disable-line react-hooks/exhaustive-deps

  async function evaluate() {
    setMsg("Running the evaluation set through the query graph as the domain bot…");
    const res = await data.evaluate(token, domain);
    if (res.ok) { setEvalRun(res.data); setMsg(`Evaluation ${res.data.run_id} finished.`); } else setMsg(detailOf(res));
  }

  async function submit(e) {
    e.preventDefault();
    if (!evalRun || !domainRow) return;
    const body = {
      product_version: form.product_version,
      corpus_version: domainRow.corpus_version,
      index_version: domainRow.index_version,
      evaluation_run_id: evalRun.run_id,
      cost_review: { estimated_monthly_usd: Number(form.estimated_monthly_usd), reviewed_by: form.reviewed_by },
      on_call_owner: form.on_call_owner,
      dashboards_url: form.dashboards_url,
      rollback_plan: form.rollback_plan,
    };
    const res = await control.submitRelease(token, domain, body);
    setMsg(res.ok ? `Release ${res.data.release_id} submitted: ${res.data.status}.` : detailOf(res));
    refresh();
  }

  async function act(id, kind) {
    const res = kind === "approve" ? await control.approve(token, id) : await control.reject(token, id, "rejected in the UI for review");
    setMsg(res.ok ? `Release ${id}: ${res.data.status}.` : detailOf(res));
    refresh();
  }

  const latest = releases[0];
  const gateSteps = GATES.map((g) => {
    const r = latest?.gate_results?.find((x) => x.gate === g);
    return { key: g, label: r?.label || g, sub: r ? r.detail : "not evaluated yet" };
  });
  const failedIndex = latest ? GATES.findIndex((g) => latest.gate_results?.find((x) => x.gate === g && !x.passed)) : -1;

  return (
    <section>
      <header className="page-head">
        <h1>Release gates</h1>
        <p>A release passes seven gates: source quality, cross-domain access control, evaluation and drift, security, SLOs, cost and operational readiness. Approvals follow the RACI and are made by a different person from the submitter.</p>
      </header>
      {!token && <div className="card warn-box">Sign in as a domain steward to submit releases.</div>}
      {msg && <div className="card notice">{msg}</div>}

      <div className="product-tabs">
        {["store_ops", "supply_chain", "hr", "loyalty_pilot"].map((d) => (
          <button key={d} className={`tab ${domain === d ? "active" : ""}`} onClick={() => setDomain(d)}>{d}</button>
        ))}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-head"><h3>Evaluation</h3><button onClick={evaluate} disabled={!token}>Run evaluation</button></div>
          {evalRun ? (
            <dl>
              <dt>Run</dt><dd className="mono">{evalRun.run_id}</dd>
              <dt>Answerable hit rate</dt><dd>{evalRun.answerable_hits}/{evalRun.answerable_total} = {evalRun.hit_rate.toFixed(2)}</dd>
              <dt>Refusal accuracy</dt><dd>{evalRun.refusals_correct}/{evalRun.unanswerable_total} = {evalRun.refusal_accuracy.toFixed(2)}</dd>
              <dt>Groundedness</dt><dd>{evalRun.groundedness.toFixed(2)}</dd>
              <dt>p95 latency</dt><dd>{evalRun.p95_latency_ms} ms</dd>
              <dt>Cross-domain probes</dt><dd>{evalRun.cross_domain_denied}/{evalRun.cross_domain_probes} denied, {evalRun.cross_domain_leaks} leaks</dd>
              <dt>Average cost</dt><dd>${evalRun.avg_cost_usd.toFixed(4)} per query</dd>
            </dl>
          ) : <p className="muted small">Run the evaluation set first. It is sent through the real query graph as this domain's bot, and the cross-domain probes come from the other bots.</p>}
        </div>

        <form className="card" onSubmit={submit}>
          <h3>Submit a release</h3>
          <p className="muted small">Corpus and index versions are taken from the domain row. Current: {domainRow?.corpus_version}.</p>
          <div className="form-grid">
            <label><span>product version</span><input value={form.product_version} onChange={(e) => setForm({ ...form, product_version: e.target.value })} /></label>
            <label><span>estimated monthly USD</span><input type="number" value={form.estimated_monthly_usd} onChange={(e) => setForm({ ...form, estimated_monthly_usd: e.target.value })} /></label>
            <label><span>FinOps reviewer</span><input value={form.reviewed_by} onChange={(e) => setForm({ ...form, reviewed_by: e.target.value })} /></label>
            <label><span>on-call owner</span><input value={form.on_call_owner} onChange={(e) => setForm({ ...form, on_call_owner: e.target.value })} /></label>
            <label><span>dashboards URL</span><input value={form.dashboards_url} onChange={(e) => setForm({ ...form, dashboards_url: e.target.value })} /></label>
            <label><span>rollback plan</span><input value={form.rollback_plan} onChange={(e) => setForm({ ...form, rollback_plan: e.target.value })} /></label>
          </div>
          <div className="ask-row"><button className="primary" disabled={!token || !evalRun}>Submit for approval</button></div>
        </form>
      </div>

      {latest && (
        <div className="card">
          <div className="card-head">
            <h3>Latest release {latest.product_version} <span className={`state ${latest.status}`}>{latest.status}</span></h3>
            {latest.status === "pending" && (
              <div className="ask-row">
                <button className="primary" onClick={() => act(latest.release_id, "approve")} disabled={!token}>Approve (as signed-in user)</button>
                <button className="ghost" onClick={() => act(latest.release_id, "reject")} disabled={!token}>Reject</button>
              </div>
            )}
          </div>
          <Pipeline steps={gateSteps} activeIndex={latest.status === "released" ? GATES.length : -1} failedIndex={failedIndex} />
          <p className="muted small">Required approvals: {latest.required_approvals?.join(", ")}. Recorded: {latest.approvals?.map((a) => `${a.role} by ${a.by}`).join("; ") || "none"}.</p>
        </div>
      )}

      <div className="card">
        <h3>Release history for {domain} <span className="chip subtle">{domainRow?.lifecycle_state}</span></h3>
        <table className="table">
          <thead><tr><th>Release</th><th>Status</th><th>Submitted by</th><th>Index</th><th>Gates</th></tr></thead>
          <tbody>{releases.map((r) => (
            <tr key={r.release_id}><td>{r.product_version}</td><td><span className={`state ${r.status}`}>{r.status}</span></td><td>{r.submitted_by}</td><td className="mono small">{r.index_version}</td>
              <td>{r.gate_results?.filter((g) => g.passed).length}/{r.gate_results?.length || 0} passed</td></tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}
