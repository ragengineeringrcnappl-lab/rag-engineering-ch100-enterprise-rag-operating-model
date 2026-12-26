import React, { useEffect, useState } from "react";
import { control, detailOf } from "../api.js";
import Pipeline from "../components/Pipeline.jsx";

const STAGES = [
  { key: "request", label: "Request", sub: "reason recorded by platform" },
  { key: "approve", label: "Approvals", sub: "domain owner, platform owner, data steward" },
  { key: "export", label: "Export", sub: "documents, sources, audit extract" },
  { key: "revoke", label: "Revoke grants", sub: "no reader can query after this point" },
  { key: "purge", label: "Purge data", sub: "documents, chunks, cache, query log" },
  { key: "verify", label: "Verify", sub: "counts are zero, evidence hash written" },
  { key: "retired", label: "Retired", sub: "lifecycle set to retired" },
];

export default function Retirement({ session }) {
  const token = session?.access_token;
  const [domain, setDomain] = useState("loyalty_pilot");
  const [ret, setRet] = useState(null);
  const [msg, setMsg] = useState("");

  async function refresh() {
    if (!token) return;
    const r = await control.retirement(token, domain);
    setRet(r.ok ? r.data : { none: detailOf(r) });
  }
  useEffect(() => { refresh(); }, [token, domain]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(fn, label) {
    const res = await fn();
    setMsg(res.ok ? `${label}: ${res.data.status || "done"}` : detailOf(res));
    refresh();
  }

  const status = ret?.status;
  const activeIndex = !status ? -1 : status === "requested" ? 1 : status === "approved" ? 2 : status === "completed" ? STAGES.length : 1;

  return (
    <section>
      <header className="page-head">
        <h1>Retirement with deletion evidence</h1>
        <p>A domain is retired in a fixed order: export its data, write the export file, revoke every grant, purge the data, verify the counts and record the evidence hash. The loyalty pilot is used for this drill because it is the synthetic, non-production domain.</p>
      </header>
      {!token && <div className="card warn-box">Sign in as the platform owner to run retirement.</div>}
      {msg && <div className="card notice">{msg}</div>}

      <div className="product-tabs">
        {["loyalty_pilot", "hr", "supply_chain", "store_ops"].map((d) => (
          <button key={d} className={`tab ${domain === d ? "active" : ""}`} onClick={() => setDomain(d)}>{d}</button>
        ))}
      </div>

      <div className="card">
        <div className="card-head">
          <h3>Retirement {ret?.retirement_id ? <span className="mono small">{ret.retirement_id}</span> : ""}</h3>
          <div className="ask-row">
            {!status && <button onClick={() => run(() => control.requestRetirement(token, domain, "Campaign ended; retire the synthetic domain"), "Requested")} disabled={!token}>Request retirement</button>}
            {status === "requested" && <button onClick={() => run(() => control.approveRetirement(token, domain), "Approval recorded")} disabled={!token}>Record approval</button>}
            {status === "approved" && <button className="primary" onClick={() => run(() => control.executeRetirement(token, domain), "Executed")} disabled={!token}>Execute retirement</button>}
          </div>
        </div>
        <Pipeline steps={STAGES} activeIndex={activeIndex} />
        {ret && !ret.none && (
          <dl>
            <dt>Status</dt><dd>{ret.status}</dd>
            <dt>Requested by</dt><dd>{ret.requested_by}</dd>
            <dt>Pending approvals</dt><dd>{ret.pending_approvals?.join(", ") || "none"}</dd>
            {ret.export_path && <><dt>Export file</dt><dd className="mono small">{ret.export_path}</dd></>}
            {ret.export_sha256 && <><dt>Export SHA-256</dt><dd className="mono small">{ret.export_sha256}</dd></>}
          </dl>
        )}
        {ret?.none && <p className="muted small">{ret.none}</p>}
      </div>
    </section>
  );
}
