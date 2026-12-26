import React from "react";

// Animated architecture diagram: one platform, three domain products, each with its own corpus, eval set and cost centre.
// Packets travel only along the decision path and the query path; the control plane never retrieves documents.
export default function Architecture() {
  const products = [
    { x: 40, label: "Store operations", sub: "store_ops · CC-STORE-100", fill: "url(#pa)" },
    { x: 330, label: "Supply chain", sub: "supply_chain · CC-SC-220", fill: "url(#pb)" },
    { x: 620, label: "HR knowledge", sub: "hr · CC-HR-310", fill: "url(#pc)" },
  ];
  return (
    <svg className="arch" viewBox="0 0 900 430" role="img" aria-label="Operating model: control plane, data plane and three domain products">
      <defs>
        <marker id="arrow2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" fill="#64748b" />
        </marker>
        <linearGradient id="cp" x1="0" x2="1"><stop offset="0" stopColor="#6366f1" /><stop offset="1" stopColor="#8b5cf6" /></linearGradient>
        <linearGradient id="dp" x1="0" x2="1"><stop offset="0" stopColor="#0ea5e9" /><stop offset="1" stopColor="#14b8a6" /></linearGradient>
        <linearGradient id="pa" x1="0" x2="1"><stop offset="0" stopColor="#f97316" /><stop offset="1" stopColor="#f59e0b" /></linearGradient>
        <linearGradient id="pb" x1="0" x2="1"><stop offset="0" stopColor="#10b981" /><stop offset="1" stopColor="#14b8a6" /></linearGradient>
        <linearGradient id="pc" x1="0" x2="1"><stop offset="0" stopColor="#ec4899" /><stop offset="1" stopColor="#a855f7" /></linearGradient>
      </defs>

      <rect x="20" y="16" width="860" height="112" rx="16" className="zone" />
      <text x="40" y="42" className="zone-label">GOVERNANCE · CONTROL PLANE · :8118</text>
      <g className="node"><rect x="40" y="56" width="150" height="56" rx="12" fill="url(#cp)" /><text x="115" y="80" textAnchor="middle">Catalogue · RACI</text><text x="115" y="98" textAnchor="middle" className="sub">tiers and lifecycle</text></g>
      <g className="node"><rect x="210" y="56" width="150" height="56" rx="12" fill="url(#cp)" /><text x="285" y="80" textAnchor="middle">Release gates</text><text x="285" y="98" textAnchor="middle" className="sub">seven gates, approvals</text></g>
      <g className="node"><rect x="380" y="56" width="150" height="56" rx="12" fill="url(#cp)" /><text x="455" y="80" textAnchor="middle">Decisions</text><text x="455" y="98" textAnchor="middle" className="sub">signed, per domain</text></g>
      <g className="node"><rect x="550" y="56" width="150" height="56" rx="12" fill="url(#cp)" /><text x="625" y="80" textAnchor="middle">SLO · cost</text><text x="625" y="98" textAnchor="middle" className="sub">shared pool allocated</text></g>
      <g className="node"><rect x="720" y="56" width="140" height="56" rx="12" fill="url(#cp)" /><text x="790" y="80" textAnchor="middle">Retirement</text><text x="790" y="98" textAnchor="middle" className="sub">export, revoke, purge</text></g>

      <rect x="20" y="146" width="860" height="112" rx="16" className="zone" />
      <text x="40" y="172" className="zone-label">QUERY PLANE · DATA PLANE · :8119 · LANGGRAPH · PGVECTOR</text>
      <g className="node"><rect x="40" y="186" width="130" height="56" rx="12" fill="url(#dp)" /><text x="105" y="210" textAnchor="middle">Identity</text><text x="105" y="228" textAnchor="middle" className="sub">signed token</text></g>
      <g className="node"><rect x="190" y="186" width="130" height="56" rx="12" fill="url(#dp)" /><text x="255" y="210" textAnchor="middle">Enforce</text><text x="255" y="228" textAnchor="middle" className="sub">bind domain + model</text></g>
      <g className="node"><rect x="340" y="186" width="200" height="56" rx="12" fill="url(#dp)" /><text x="440" y="210" textAnchor="middle">Retrieve, generate</text><text x="440" y="228" textAnchor="middle" className="sub">domain_id filter always</text></g>
      <g className="node"><rect x="560" y="186" width="150" height="56" rx="12" fill="url(#dp)" /><text x="635" y="210" textAnchor="middle">Verify, audit</text><text x="635" y="228" textAnchor="middle" className="sub">groundedness, evidence</text></g>
      <g className="node"><rect x="730" y="186" width="130" height="56" rx="12" fill="url(#dp)" /><text x="795" y="210" textAnchor="middle">Evaluation</text><text x="795" y="228" textAnchor="middle" className="sub">probes, eval sets</text></g>

      {products.map((p, i) => (
        <g key={p.label} className="fade-in" style={{ animationDelay: `${i * 120}ms` }}>
          <rect x={p.x} y="304" width="250" height="78" rx="14" className="zone" />
          <rect x={p.x + 14} y="316" width="222" height="52" rx="12" fill={p.fill} />
          <text x={p.x + 125} y="338" textAnchor="middle" className="prod-title">{p.label}</text>
          <text x={p.x + 125} y="356" textAnchor="middle" className="prod-sub">{p.sub}</text>
        </g>
      ))}

      <path d="M190 84 L210 84" className="edge" markerEnd="url(#arrow2)" />
      <path id="decision" d="M455 112 L455 186" className="edge cross" markerEnd="url(#arrow2)" />
      <path id="query" d="M170 214 L190 214" className="edge" markerEnd="url(#arrow2)" />
      <path id="retrieve" d="M340 214 L340 250 L470 250 L470 304" className="edge" markerEnd="url(#arrow2)" />
      <circle r="5" className="packet"><animateMotion dur="3.6s" repeatCount="indefinite"><mpath href="#decision" /></animateMotion></circle>
      <circle r="5" className="packet alt"><animateMotion dur="4.2s" begin="1.4s" repeatCount="indefinite"><mpath href="#retrieve" /></animateMotion></circle>

      <text x="450" y="412" textAnchor="middle" className="caption">Every domain has its own corpus, evaluation set and cost centre. A query can only read the domain its decision names.</text>
    </svg>
  );
}
