import React, { useEffect, useState } from "react";
import { control, detailOf } from "../api.js";

export default function Operations({ session }) {
  const token = session?.access_token;
  const [slo, setSlo] = useState(null);
  const [cost, setCost] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [msg, setMsg] = useState("");
  const [inc, setInc] = useState({ domain_id: "store_ops", kind: "source_defect", summary: "Returns procedure shows an old window." });

  async function refresh() {
    if (!token) return;
    const [s, c, i] = await Promise.all([control.slo(token), control.cost(token), control.incidents(token)]);
    if (s.ok) setSlo(s.data);
    if (c.ok) setCost(c.data);
    if (i.ok) setIncidents(i.data);
  }
  useEffect(() => { refresh(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  async function report(e) {
    e.preventDefault();
    const res = await control.reportIncident(token, inc);
    setMsg(res.ok ? `Incident ${res.data.incident_id} routed to ${res.data.route?.accountable || "the owner"}.` : detailOf(res));
    refresh();
  }

  const maxCost = Math.max(1, ...(cost?.rows || []).map((r) => r.budget_usd));

  return (
    <section>
      <header className="page-head">
        <h1>SLOs, cost and incidents</h1>
        <p>Each domain reports its own service levels. Shared platform cost is allocated to domains in whole cents, and the allocations reconcile to the pool. Incidents route to the accountable owner from the RACI.</p>
      </header>
      {!token && <div className="card warn-box">Sign in to see the operating reports.</div>}
      {msg && <div className="card notice">{msg}</div>}

      <div className="card">
        <h3>Service levels {slo && <span className="muted small">generated {slo.generated_on}</span>}</h3>
        <table className="table">
          <thead><tr><th>Domain</th><th>Tier</th><th>Queries</th><th>Attained</th><th>Stale sources</th><th>Measures</th></tr></thead>
          <tbody>
            {(slo?.domains || []).map((d) => (
              <tr key={d.domain_id}>
                <td>{d.domain_id}</td><td>{d.service_tier}</td><td>{d.queries}</td>
                <td><span className={`state ${d.attained === d.total ? "production" : "suspended"}`}>{d.attained}/{d.total} · {d.attainment_pct}%</span></td>
                <td>{d.stale_sources?.length ? d.stale_sources.join(", ") : "none"}</td>
                <td className="small">{d.slos.map((s) => `${s.slo} ${s.measured}${s.unit === "%" ? "%" : s.unit === "ms" ? " ms" : ""} (target ${s.target})`).join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h3>Cost allocation <span className="muted small">shared pool {cost ? `$${cost.shared_usd.toFixed(2)}` : ""}</span></h3>
        {(cost?.rows || []).map((r) => (
          <div className="bar-row" key={r.domain_id}>
            <div className="bar-label">{r.domain_id} <span className="mono small muted">{r.cost_centre}</span></div>
            <div className="bar-track"><div className={`bar-fill ${r.budget_used_pct > 100 ? "over" : ""}`} style={{ width: `${Math.min(100, (r.total_usd / maxCost) * 100)}%` }} /></div>
            <div className="bar-value">${r.total_usd.toFixed(2)} of ${r.budget_usd.toFixed(0)} ({r.budget_used_pct}%)</div>
          </div>
        ))}
        <p className="muted small">Allocation is by query share of the shared platform pool, in integer cents. Storage is charged per 1,000 chunks per month. Figures are estimates from the synthetic run, not invoices.</p>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Incidents</h3>
          {incidents.length === 0 && <p className="muted small">No incidents recorded.</p>}
          {incidents.map((i) => (
            <div className="incident" key={i.incident_id}>
              <div><span className="chip">{i.kind}</span> <span className="mono small">{i.incident_id}</span> {i.domain_id}</div>
              <div>{i.summary}</div>
              <div className="muted small">Accountable: {i.route?.accountable} · first response in {i.route?.response_window_minutes} min · {i.route?.escalation?.[0]}</div>
            </div>
          ))}
        </div>
        <form className="card" onSubmit={report}>
          <h3>Report an incident</h3>
          <div className="form-grid">
            <label><span>domain</span><select value={inc.domain_id} onChange={(e) => setInc({ ...inc, domain_id: e.target.value })}>{["store_ops", "supply_chain", "hr", "loyalty_pilot"].map((d) => <option key={d}>{d}</option>)}</select></label>
            <label><span>kind</span><select value={inc.kind} onChange={(e) => setInc({ ...inc, kind: e.target.value })}>{["source_defect", "access", "quality", "availability", "cost"].map((k) => <option key={k}>{k}</option>)}</select></label>
            <label className="wide"><span>summary</span><input value={inc.summary} onChange={(e) => setInc({ ...inc, summary: e.target.value })} /></label>
          </div>
          <div className="ask-row"><button className="primary" disabled={!token}>Report and route</button></div>
        </form>
      </div>
    </section>
  );
}
