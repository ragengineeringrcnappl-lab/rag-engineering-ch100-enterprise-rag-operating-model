import React, { useEffect, useState } from "react";
import { control } from "../api.js";

export default function Governance() {
  const [catalogue, setCatalogue] = useState([]);
  const [raci, setRaci] = useState(null);
  const [tiers, setTiers] = useState(null);
  const [lifecycle, setLifecycle] = useState(null);

  useEffect(() => {
    control.catalogue().then((r) => r.ok && setCatalogue(r.data));
    control.raci().then((r) => r.ok && setRaci(r.data));
    control.tiers().then((r) => r.ok && setTiers(r.data));
    control.lifecycle().then((r) => r.ok && setLifecycle(r.data));
  }, []);

  const tierList = Array.isArray(tiers) ? tiers : Object.entries(tiers || {}).map(([name, v]) => ({ name, ...(typeof v === "object" ? v : { summary: String(v) }) }));

  return (
    <section>
      <header className="page-head">
        <h1>Governance, RACI and service catalogue</h1>
        <p>The platform team owns shared services. Domain owners are accountable for their sources and outcomes. These pages are public so any team can read the rules before it asks for a domain.</p>
      </header>

      <div className="card">
        <h3>Service catalogue <span className="muted small">{catalogue.length} services</span></h3>
        <table className="table">
          <thead><tr><th>Service</th><th>Owner</th><th>Provides</th><th>Consumers</th><th>Where</th></tr></thead>
          <tbody>{catalogue.map((s) => (
            <tr key={s.service}><td className="mono">{s.service}</td><td>{s.owner_role}</td><td className="small">{s.provides}</td><td className="small">{(s.consumers || []).join(", ")}</td><td className="mono small">{s.endpoint}<br />{s.code}</td></tr>
          ))}</tbody>
        </table>
      </div>

      <div className="card">
        <h3>RACI matrix</h3>
        {raci && (
          <table className="table raci">
            <thead><tr><th>Activity</th>{raci.roles.map((r) => <th key={r}>{r}</th>)}</tr></thead>
            <tbody>{Object.entries(raci.matrix).map(([activity, cells]) => (
              <tr key={activity}><td>{activity.replace(/_/g, " ")}</td>{raci.roles.map((r) => <td key={r} className="raci-cell">{cells[r] || "-"}</td>)}</tr>
            ))}</tbody>
          </table>
        )}
        <p className="muted small">R = responsible, A = accountable, C = consulted, I = informed. This is the matrix proposed in the chapter's PRD. Your organisation should confirm it before use.</p>
      </div>

      <div className="grid-2">
        <div className="card">
          <h3>Service tiers</h3>
          {tierList.map((t) => (
            <div className="tier" key={t.name}>
              <div className="tier-name">{t.name.replace(/_/g, " ")}</div>
              <div className="small muted">{t.summary || JSON.stringify(t).slice(0, 240)}</div>
            </div>
          ))}
        </div>
        <div className="card">
          <h3>Lifecycle</h3>
          <div className="chips">{(lifecycle?.states || []).map((s) => <span key={s} className={`state ${s}`}>{s}</span>)}</div>
          <p className="muted small">Manual transitions: {(lifecycle?.manual || []).join(", ")}. Release transitions run through the gates: {(lifecycle?.release || []).join(", ")}.</p>
        </div>
      </div>
    </section>
  );
}
