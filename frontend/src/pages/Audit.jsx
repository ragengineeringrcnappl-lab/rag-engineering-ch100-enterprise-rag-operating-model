import React, { useEffect, useState } from "react";
import { control } from "../api.js";

export default function Audit({ session }) {
  const token = session?.access_token;
  const [events, setEvents] = useState([]);
  const [filter, setFilter] = useState("");

  async function refresh() {
    if (!token) return;
    const res = await control.audit(token);
    if (res.ok) setEvents(res.data);
  }
  useEffect(() => { refresh(); }, [token]); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = events.filter((e) => !filter || e.domain_id === filter || e.decision === filter || e.reason_code === filter);

  return (
    <section>
      <header className="page-head">
        <h1>Audit trail</h1>
        <p>Every decision and every query writes an append-only event. The table is protected by a trigger that rejects updates and deletes. Questions appear only as a SHA-256 hash.</p>
      </header>
      {!token && <div className="card warn-box">Sign in as the platform owner or a domain steward to read the audit trail.</div>}
      <div className="card">
        <div className="card-head">
          <h3>Latest events</h3>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="filter audit">
            <option value="">all</option>
            {["store_ops", "supply_chain", "hr", "loyalty_pilot"].map((d) => <option key={d} value={d}>{d}</option>)}
            <option value="deny">denied</option>
            <option value="CROSS_DOMAIN_DENIED">cross-domain denied</option>
          </select>
          <button onClick={refresh} disabled={!token}>Refresh</button>
        </div>
        <table className="table audit">
          <thead><tr><th>#</th><th>Time</th><th>Service</th><th>Domain</th><th>Subject</th><th>Action</th><th>Decision</th><th>Reason</th><th>Question hash</th></tr></thead>
          <tbody>{shown.map((e) => (
            <tr key={e.id}>
              <td>{e.id}</td><td className="small">{String(e.event_time).slice(11, 19)}</td><td className="small">{e.service_identity}</td><td>{e.domain_id}</td><td>{e.subject_id}</td><td className="small">{e.action}</td>
              <td><span className={`verdict small ${e.decision === "deny" ? "deny" : "allow"}`}>{e.decision}</span></td><td className="small">{e.reason_code}</td>
              <td className="mono small">{e.question_sha256 ? e.question_sha256.slice(0, 12) : ""}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
    </section>
  );
}
