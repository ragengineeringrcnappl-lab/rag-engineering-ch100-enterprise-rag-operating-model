import React, { useState } from "react";
import Quiz from "../components/Quiz.jsx";
import { QUIZZES } from "../content/kb.js";

const TOPICS = [
  { key: "about", label: "About this project" },
  { key: "glossary", label: "Term glossary" },
  { key: "tools", label: "Tools and frameworks" },
  { key: "code", label: "Explain the code" },
];

export default function CheckUnderstanding() {
  const [topic, setTopic] = useState("about");
  return (
    <section>
      <header className="page-head">
        <h1>Check My Understanding</h1>
        <p>Each topic has at least seven questions. Answer them and read the explanation after each one.</p>
      </header>
      <div className="product-tabs">
        {TOPICS.map((t) => <button key={t.key} className={`tab ${topic === t.key ? "active" : ""}`} onClick={() => setTopic(t.key)}>{t.label} ({QUIZZES[t.key].length})</button>)}
      </div>
      <Quiz key={topic} questions={QUIZZES[topic]} />
    </section>
  );
}
