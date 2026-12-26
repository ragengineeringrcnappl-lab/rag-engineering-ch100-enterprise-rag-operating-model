import React, { useEffect, useState } from "react";
import { control, data, detailOf } from "../api.js";

const EMPTY = { source_id: "", title: "", authoritative_owner: "", classification: "public", refresh_slo_days: 30, last_updated: "2026-12-01", retention_policy: "Keep current version for 3 years", deletion_contract: "Remove from index within 24 hours of retirement", access_scope: "reader:" };

export default function Sources({ session }) {
  const token = session?.access_token;
  const [domain, setDomain] = useState("store_ops");
  const [sources, setSources] = useState([]);
  const [form, setForm] = useState(EMPTY);
  const [msg, setMsg] = useState("");
  const [report, setReport] = useState(null);

  async function refresh() {
    if (!token) return;
    const res = await control.sources(token, domain);
    if (res.ok) setSources(res.data);
  }
  useEffect(() => { refresh(); }, [token, domain]); // eslint-disable-line react-hooks/exhaustive-deps

  async function register(e) {
    e.preventDefault();
    const body = { ...form, refresh_slo_days: Number(form.refresh_slo_days), access_scope: form.access_scope.split(",").map((s) => s.trim()).filter(Boolean) };
    const res = await control.registerSource(token, domain, body);
    setMsg(res.ok ? `Registered ${res.data.source_id} with owner ${res.data.authoritative_owner}.` : detailOf(res));
    refresh();
  }

  async function ingest() {
    const res = await data.ingest(token, domain);
    setReport(res.ok ? res.data : { error: detailOf(res) });
  }

  return (
    <section>
      <header className="page-head">
        <h1>Sources and owners</h1>
        <p>Every source has a named owner, a classification, a refresh SLO, a retention policy and a deletion contract. Ingestion accepts only registered, active and owned sources from the domain it belongs to.</p>
      </header>
      {!token && <div className="card warn-box">Sign in to register sources.</div>}
      {msg && <div className="card notice">{msg}</div>}

      <div className="product-tabs">
        {["store_ops", "supply_chain", "hr", "loyalty_pilot"].map((d) => (
          <button key={d} className={`tab ${domain === d ? "active" : ""}`} onClick={() => setDomain(d)}>{d}</button>
        ))}
      </div>

      <div className="card">
        <div className="card-head"><h3>Registered sources ({sources.length})</h3>
          <button onClick={ingest} disabled={!token}>Ingest the fixture corpus</button>
        </div>
        {report && (report.error ? <p className="deny-text">{report.error}</p> : (
          <p className="muted small">Ingested {report.documents_ingested} of {report.documents_seen} documents ({report.documents_skipped} skipped), {report.chunks_written} chunks. Corpus {report.corpus_version}.</p>
        ))}
        <table className="table">
          <thead><tr><th>Source</th><th>Owner</th><th>Class</th><th>Refresh</th><th>Last updated</th><th>Freshness</th><th>Access</th></tr></thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.source_id}>
                <td><div>{s.title}</div><div className="mono small muted">{s.source_id}</div></td>
                <td>{s.authoritative_owner}</td>
                <td><span className={`chip ${s.classification}`}>{s.classification}</span></td>
                <td>{s.refresh_slo_days} d</td>
                <td>{s.last_updated}</td>
                <td><span className={`state ${s.freshness === "fresh" ? "production" : "suspended"}`}>{s.freshness}</span></td>
                <td className="small">{s.access_scope.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <form className="card" onSubmit={register}>
        <h3>Register a source</h3>
        <p className="muted small">Owners must be named people. Access scope may not name another domain.</p>
        <div className="form-grid">
          {Object.keys(EMPTY).map((k) => (
            <label key={k}>
              <span>{k.replace(/_/g, " ")}</span>
              {k === "classification" ? (
                <select value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })}>
                  {["public", "internal", "restricted"].map((v) => <option key={v}>{v}</option>)}
                </select>
              ) : (
                <input value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
              )}
            </label>
          ))}
        </div>
        <div className="ask-row"><button className="primary" disabled={!token}>Register source</button></div>
      </form>
    </section>
  );
}
