import React from "react";
import { ABOUT, GLOSSARY, TOOLS, CODE_GUIDE } from "../content/kb.js";
import Architecture from "../components/Architecture.jsx";

export default function KnowledgeBase({ section, onNavigate }) {
  if (section === "kb-glossary") {
    return (
      <section>
        <header className="page-head"><h1>Term glossary</h1><p>The words this chapter uses, in the order you meet them.</p></header>
        <dl className="glossary">
          {GLOSSARY.map((g) => (<React.Fragment key={g.term}><dt>{g.term}</dt><dd>{g.def}</dd></React.Fragment>))}
        </dl>
        <button onClick={() => onNavigate("check")}>Check my understanding of the glossary</button>
      </section>
    );
  }
  if (section === "kb-tools") {
    return (
      <section>
        <header className="page-head"><h1>Tools and frameworks</h1><p>What each tool does here, and why it was chosen over the alternatives.</p></header>
        <div className="grid-2">
          {TOOLS.map((t) => (
            <div className="card" key={t.name}><h3>{t.name}</h3><p className="small"><strong>Role:</strong> {t.role}</p><p className="small"><strong>Why here:</strong> {t.why}</p><p className="small mono muted"><strong>Where:</strong> {t.where}</p></div>
          ))}
        </div>
      </section>
    );
  }
  if (section === "kb-code") {
    return (
      <section>
        <header className="page-head"><h1>Explain the code</h1><p>One question, followed through the files in the order it runs. Open each file next to this page.</p></header>
        <ol className="walkthrough">
          {CODE_GUIDE.map((c, i) => (
            <li key={i} className="fade-in" style={{ animationDelay: `${i * 70}ms` }}>
              <div className="walk-num">{i + 1}</div>
              <div><div className="mono small">{c.file}</div><div className="small">{c.what}</div></div>
            </li>
          ))}
        </ol>
        <button onClick={() => onNavigate("check")}>Check my understanding of the code</button>
      </section>
    );
  }
  return (
    <section>
      <header className="page-head"><h1>About this project</h1><p>Chapter 100 of the RAG Engineering volume: one governed platform for several domain products.</p></header>
      <div className="card"><Architecture /></div>
      {ABOUT.map((s) => (
        <div className="card" key={s.title}><h3>{s.title}</h3>{s.body.map((p, i) => <p key={i}>{p}</p>)}</div>
      ))}
      <button onClick={() => onNavigate("check")}>Check my understanding of this project</button>
    </section>
  );
}
