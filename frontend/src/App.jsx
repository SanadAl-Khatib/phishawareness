import React, { useState, useEffect } from "react";
import { getSession, setSession, recompute, downloadEmployeesCsv, logout } from "./api.js";
import AccountLink from "./components/AccountLink.jsx";
import Entrance from "./components/Entrance.jsx";
import Overview from "./components/Overview.jsx";
import People from "./components/People.jsx";
import EmployeeDrawer from "./components/EmployeeDrawer.jsx";
import Manage from "./components/Manage.jsx";
import Trends from "./components/Trends.jsx";

// `initialLink`: the token of an emailed account link this page was opened
// with (main.jsx takes it out of the address first - link.js).
export default function App({ initialLink = null }) {
  const [session, setSess] = useState(getSession());
  const [link, setLink] = useState(initialLink);
  const [arrival, setArrival] = useState(null);   // {email, notice} after a link was used
  const [tab, setTab] = useState("overview");
  const [selected, setSelected] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [recomputing, setRecomputing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [notice, setNotice] = useState("");

  function handleSession(s) {
    setSession(s);
    setSess(s);
    setArrival(null);
    setTab("overview");
    setNotice("");     // never show the previous session's error
  }

  // A link was used: its account signs in next (Gate 1 Q2 - Phase 6 puts
  // 2FA enrolment here). Whoever was signed in at this browser is signed out
  // first, so the new account never inherits their session.
  function linkDone(email) {
    if (session) {
      setSess(null);
      setSelected(null);
      logout();
    }
    setArrival({ email, notice: "Your password is set - sign in with it." });
    setLink(null);
  }

  async function signOut() {
    setSess(null);
    setSelected(null);
    setNotice("");
    await logout(); // clears the httpOnly session cookie server-side
  }

  // If any API call reports the token expired, return to the login screen.
  useEffect(() => {
    const onExpire = () => {
      setSess(null);
      setSelected(null);
      setNotice("");
    };
    window.addEventListener("phish-unauthorized", onExpire);
    return () => window.removeEventListener("phish-unauthorized", onExpire);
  }, []);

  if (link !== null) {
    return <AccountLink token={link} onDone={linkDone} onCancel={() => setLink(null)} />;
  }
  if (!session) return <Entrance onSession={handleSession} arrival={arrival} />;

  const tid = session.tenant_id;
  const canRecompute = ["super_admin", "org_admin", "operator"].includes(session.role);
  const canManage = ["super_admin", "org_admin", "operator"].includes(session.role);

  // A 401 signs the user out (api.js); anything else is shown here - these
  // two actions have no view of their own to report into (audit H18).
  async function doRecompute() {
    setRecomputing(true);
    setNotice("");
    try {
      await recompute(tid);
      setSelected(null);
      setRefreshKey((k) => k + 1); // re-fetch the active view
    } catch (e) {
      if (e.status !== 401) setNotice(`Recompute failed: ${e.message}`);
    } finally {
      setRecomputing(false);
    }
  }

  async function doExport() {
    setExporting(true);
    setNotice("");
    try { await downloadEmployeesCsv(tid); } catch (e) { setNotice(`Export failed: ${e.message}`); }
    finally { setExporting(false); }
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brandmark">
          <div className="glyph">◇</div>
          <div>
            <div className="title">Phishing Risk Console</div>
            <div className="subtitle">Risk scoring &amp; analytics</div>
          </div>
        </div>
        <nav className="tabs">
          <button className={`tab ${tab === "overview" ? "active" : ""}`} onClick={() => setTab("overview")}>Overview</button>
          <button className={`tab ${tab === "people" ? "active" : ""}`} onClick={() => setTab("people")}>People</button>
          <button className={`tab ${tab === "trends" ? "active" : ""}`} onClick={() => setTab("trends")}>Trends</button>
          {canManage && (
            <button className={`tab ${tab === "manage" ? "active" : ""}`} onClick={() => setTab("manage")}>Manage</button>
          )}
        </nav>
        <div className="spacer" />
        <button className="ghost-btn" onClick={doExport} disabled={exporting} title="Export risk scores as CSV">
          {exporting ? <><span className="spinner" />Exporting...</> : "⬇ Export"}
        </button>
        {canRecompute && (
          <button className="ghost-btn" onClick={doRecompute} disabled={recomputing} title="Recompute scores from the latest events">
            {recomputing ? <><span className="spinner" />Recomputing...</> : "↻ Recompute"}
          </button>
        )}
        <div className="who">
          <div className="email">{session.email}</div>
          <div className="role">
            {(session.role || "").replace("_", " ")}
            {session.department_scope ? ` - ${session.department_scope}` : ""}
          </div>
        </div>
        <button className="ghost-btn" onClick={signOut}>Sign out</button>
      </header>

      <main className="main">
        {notice && (
          <div className="banner banner-error" role="alert">
            {notice}{" "}
            <button className="btn-ghost btn-sm" onClick={() => setNotice("")} aria-label="Dismiss error">Dismiss</button>
          </div>
        )}
        {tab === "overview" && <Overview tenantId={tid} refreshKey={refreshKey} />}
        {tab === "people" && <People tenantId={tid} onSelect={setSelected} refreshKey={refreshKey} />}
        {tab === "trends" && <Trends tenantId={tid} refreshKey={refreshKey} />}
        {tab === "manage" && canManage && <Manage key={tid} tenantId={tid} role={session.role} email={session.email} />}
      </main>

      {selected && (
        <EmployeeDrawer
          tenantId={tid}
          employeeId={selected}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}
