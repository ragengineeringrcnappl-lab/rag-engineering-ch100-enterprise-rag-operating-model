import React, { useEffect, useState } from "react";
import { control, data } from "../api.js";

function Paths({ spec, title }) {
  const rows = [];
  Object.entries(spec?.paths || {}).forEach(([path, ops]) => {
    Object.entries(ops).forEach(([method, op]) => {
      if (!["get", "post", "put", "delete", "patch"].includes(method)) return;
      if ((op.tags || []).includes("internal")) return;
      rows.push({ method: method.toUpperCase(), path, summary: op.summary || "" });
    });
  });
  return (
    <div className="card">
      <h3>{title} <span className="muted small">{rows.length} public operations</span></h3>
      <table className="table">
        <thead><tr><th>Method</th><th>Path</th><th>Summary</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.method + r.path}><td><span className={`method ${r.method}`}>{r.method}</span></td><td className="mono small">{r.path}</td><td className="small">{r.summary}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

export default function ApiReference() {
  const [control_, setControl] = useState(null);
  const [data_, setData] = useState(null);
  useEffect(() => {
    control.openapi().then((r) => r.ok && setControl(r.data));
    data.openapi().then((r) => r.ok && setData(r.data));
  }, []);
  return (
    <section>
      <header className="page-head">
        <h1>API reference</h1>
        <p>Both services publish OpenAPI. The interactive Swagger pages are linked from the top bar. The tables below are generated from the live specs.</p>
      </header>
      <div className="grid-2">
        <div className="card"><h3>Control plane</h3><p className="muted small">Port 8118. Governance, catalogue, releases, retirement.</p><a href="http://localhost:8118/docs" target="_blank" rel="noreferrer">Open Swagger</a></div>
        <div className="card"><h3>Data plane</h3><p className="muted small">Port 8119. Domain queries, ingestion, evaluation.</p><a href="http://localhost:8119/docs" target="_blank" rel="noreferrer">Open Swagger</a></div>
      </div>
      <Paths spec={control_} title="Control plane operations" />
      <Paths spec={data_} title="Data plane operations" />
    </section>
  );
}
