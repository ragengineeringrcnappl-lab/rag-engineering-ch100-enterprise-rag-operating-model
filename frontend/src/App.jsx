import React, { useEffect, useState } from "react";
import { control } from "./api.js";
import Ask from "./pages/Ask.jsx";
import Domains from "./pages/Domains.jsx";
import Sources from "./pages/Sources.jsx";
import Releases from "./pages/Releases.jsx";
import Operations from "./pages/Operations.jsx";
import Retirement from "./pages/Retirement.jsx";
import Governance from "./pages/Governance.jsx";
import Audit from "./pages/Audit.jsx";
import ApiReference from "./pages/ApiReference.jsx";
import KnowledgeBase from "./pages/KnowledgeBase.jsx";
import CheckUnderstanding from "./pages/CheckUnderstanding.jsx";

const MENU = [
  { key: "ask", label: "Ask across domains", icon: "◎" },
  { key: "domains", label: "Domains & lifecycle", icon: "⬡" },
  { key: "sources", label: "Sources & owners", icon: "⛁" },
  { key: "releases", label: "Release gates", icon: "⛨" },
  { key: "ops", label: "SLOs & cost", icon: "▲" },
  { key: "retire", label: "Retirement", icon: "⌫" },
  { key: "governance", label: "Governance & RACI", icon: "▦" },
  { key: "audit", label: "Audit trail", icon: "☰" },
  { key: "api", label: "API reference", icon: "</>" },
];

const KB_MENU = [
  { key: "kb-about", label: "About this Project", icon: "ⓘ" },
  { key: "kb-glossary", label: "Term Glossary", icon: "Aa" },
  { key: "kb-tools", label: "Tools & Frameworks", icon: "⚙" },
  { key: "kb-code", label: "Explain the Code", icon: "{ }" },
];

const FALLBACK_USERS = [
  { user_id: "store-lee", name: "Sam Lee", roles: ["reader:store_ops", "reader:loyalty_pilot"] },
];

export default function App() {
  const [view, setView] = useState("ask");
  const [users, setUsers] = useState(FALLBACK_USERS);
  const [userId, setUserId] = useState("store-lee");
  const [session, setSession] = useState(null);
  const [loginError, setLoginError] = useState("");
  const [menuOpen, setMenuOpen] = useState(true);

  useEffect(() => {
    control.identities().then((res) => { if (res.ok && Array.isArray(res.data)) setUsers(res.data); });
  }, []);

  useEffect(() => { signIn(userId); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function signIn(id) {
    setUserId(id);
    const res = await control.login(id);
    if (res.ok) {
      setSession(res.data);
      setLoginError("");
    } else {
      setSession(null);
      setLoginError(res.data?.detail || "login failed");
    }
  }

  const roles = session?.roles || [];
  const current = users.find((u) => u.user_id === userId);

  function Item({ item }) {
    const active = view === item.key;
    return (
      <button className={`nav-item ${active ? "active" : ""}`} onClick={() => setView(item.key)}>
        <span className="nav-icon">{item.icon}</span>
        <span>{item.label}</span>
      </button>
    );
  }

  const kbActive = KB_MENU.some((k) => k.key === view);

  return (
    <div className={`shell ${menuOpen ? "" : "collapsed"}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="logo">RK</div>
          <div>
            <div className="brand-title">Retail Knowledge Platform</div>
            <div className="brand-sub">Chapter 100 · Operating model</div>
          </div>
        </div>

        <nav className="menu">
          <div className="menu-label">Workspace</div>
          {MENU.map((item) => <Item key={item.key} item={item} />)}

          <div className="menu-label">Knowledge Base</div>
          <div className={`kb-group ${kbActive ? "open" : ""}`}>
            {KB_MENU.map((item) => <Item key={item.key} item={item} />)}
          </div>
        </nav>

        <div className="menu-bottom">
          <button className={`nav-item ${view === "check" ? "active" : ""}`} onClick={() => setView("check")}>
            <span className="nav-icon">✓</span>
            <span>Check My Understanding</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <button className="ghost" onClick={() => setMenuOpen(!menuOpen)} aria-label="toggle menu">☰</button>
          <div className="signin">
            <select value={userId} onChange={(e) => signIn(e.target.value)} aria-label="synthetic identity">
              {users.map((u) => <option key={u.user_id} value={u.user_id}>{u.name} · {u.user_id}</option>)}
            </select>
            {session ? (
              <span className="chip" title={roles.join(", ")}>
                {session.display_name} · {roles.length} roles
              </span>
            ) : (
              <span className="chip warn">{loginError || "signing in…"}</span>
            )}
            <span className="chip subtle"><a href="http://localhost:8118/docs" target="_blank" rel="noreferrer">Control Swagger</a></span>
            <span className="chip subtle"><a href="http://localhost:8119/docs" target="_blank" rel="noreferrer">Data Swagger</a></span>
          </div>
        </header>

        <main className="content" key={view}>
          {view === "ask" && <Ask session={session} />}
          {view === "domains" && <Domains session={session} />}
          {view === "sources" && <Sources session={session} />}
          {view === "releases" && <Releases session={session} />}
          {view === "ops" && <Operations session={session} />}
          {view === "retire" && <Retirement session={session} />}
          {view === "governance" && <Governance />}
          {view === "audit" && <Audit session={session} />}
          {view === "api" && <ApiReference />}
          {view.startsWith("kb-") && <KnowledgeBase section={view} onNavigate={setView} />}
          {view === "check" && <CheckUnderstanding />}
        </main>
        <span hidden>{current?.description}</span>
      </div>
    </div>
  );
}
