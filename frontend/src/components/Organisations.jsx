import React, { useEffect, useId, useRef, useState } from "react";
import { DEV_OUTBOX_URL, createOrganisation, recompute, seedSample } from "../api.js";
import { focusIsStill } from "../hooks.js";
import { localDate } from "../time.js";
import ScrollBox from "./ScrollBox.jsx";

// The super administrator's organisations (audit N6, decision G): the list,
// a new organisation together with its first administrator's invitation,
// and - on development servers only - sample data. The list itself lives in
// App (the top bar's organisation picker shows it too).
const blank = { name: "", admin_email: "" };
const SAMPLE_OFF = "Sample data is only available on a development server.";

export default function Organisations({ view, orgs, error, onReload, current, onOpen, sampleOff, onSampleOff }) {
  const headId = useId();
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState("");            // "create" | "sample"
  const [err, setErr] = useState("");
  const [done, setDone] = useState(null);          // {text, outbox}
  const heading = useRef(null);                    // "Try again": the focus stays on the panel
  const toggle = useRef(null);                     // "+ New organisation": focus comes back here
  const firstField = useRef(null);
  const message = useRef(null);                    // the status region
  useEffect(() => { if (showForm) firstField.current?.focus(); }, [showForm]);

  async function create(e) {
    e.preventDefault();
    if (busy) return;
    const from = document.activeElement;
    setBusy("create"); setErr(""); setDone(null);
    try {
      const o = await createOrganisation(form.name.trim(), form.admin_email);
      setDone({ text: `${o.name} created - invitation sent to ${form.admin_email}.`, outbox: o.outbox });
      setForm(blank); setShowForm(false);
      if (focusIsStill(from)) toggle.current?.focus();
      onReload();
    } catch (ex) { setErr(ex.message); } finally { setBusy(""); }
  }

  // Synthetic people and campaigns, no logins (Phase 5b-1); scored at once so the
  // dashboards have something to show. Anywhere but development: a plain 404.
  async function sample() {
    if (busy) return;
    const from = document.activeElement;
    setBusy("sample"); setErr(""); setDone(null);
    try {
      const s = await seedSample();
      try {
        await recompute(s.tenant_id);
        setDone({ text: `Sample organisation "${s.tenant_name}" loaded: ${s.employees} people, `
                        + `${s.campaigns} campaigns, scores computed.` });
      } catch (ex) {
        setErr(`Sample organisation "${s.tenant_name}" loaded, but its scores could not be computed: ${ex.message}`);
      }
      onReload();
    } catch (ex) {
      if (ex.status === 404) {
        onSampleOff();                             // the button goes: the focus goes to why
        if (focusIsStill(from)) message.current?.focus();
      } else setErr(ex.message);
    } finally { setBusy(""); }
  }

  return (
    <div className="panel fade-in" ref={view}>
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1} id={headId}>All organisations</h2>
        <div className="section-actions">
          {!sampleOff && (
            <button className="btn btn-xs" onClick={sample} aria-disabled={!!busy || undefined}>
              {busy === "sample" ? "Loading..." : "Load sample data"}
            </button>
          )}
          <button className="btn btn-xs" ref={toggle} aria-expanded={showForm} aria-controls="org-form"
                  onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Cancel" : "+ New organisation"}
          </button>
        </div>
      </div>

      {showForm && (
        <form className="form-panel" id="org-form" onSubmit={create}>
          <div className="form-grid">
            <div className="form-field"><label htmlFor="org-name">Name</label>
              <input id="org-name" ref={firstField} required value={form.name} maxLength={200}
                     onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
            <div className="form-field"><label htmlFor="org-admin">First administrator's email</label>
              <input id="org-admin" required type="email" value={form.admin_email} autoComplete="off"
                     onChange={(e) => setForm({ ...form, admin_email: e.target.value })} /></div>
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" disabled={!form.name.trim() || !form.admin_email}
                    aria-disabled={!!busy || undefined}>
              {busy === "create" ? "Creating..." : "Create and invite"}
            </button>
            <span className="faint" style={{ fontSize: 12 }}>
              The administrator gets an email with a link to choose their own password.
            </span>
          </div>
        </form>
      )}

      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1}
           className={done ? "banner banner-ok" : sampleOff ? "banner banner-info" : undefined}>
        {done ? done.text : sampleOff ? SAMPLE_OFF : ""}
        {done?.outbox && (
          <> Development server: the invitation is in the{" "}
            <a href={DEV_OUTBOX_URL} target="_blank" rel="noopener noreferrer">dev outbox</a>, not sent.</>
        )}
      </div>
      <div role="alert" className={err || error ? "banner banner-error" : undefined}>{err || error}</div>

      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={headId}>
        {error ? (
          <div className="center-msg"><button className="btn" onClick={() => { heading.current?.focus(); onReload(); }}>Try again</button></div>
        ) : !orgs ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : orgs.length === 0 ? (
          <div className="center-msg">No organisations yet - create the first one.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th><th>Users</th><th>Invited</th><th>People</th><th>Created</th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {orgs.map((o) => (
                <tr key={o.id}>
                  <th scope="row" className="name" id={`org-${o.id}`}>{o.name}</th>
                  <td>{o.users}</td>
                  <td>{o.invited}</td>
                  <td>{o.employees}</td>
                  <td className="dim">{localDate(o.created_at) || "-"}</td>
                  <td className="actions">
                    {o.id === current ? (
                      <span className="faint" style={{ fontSize: 11 }}>Open now</span>
                    ) : (
                      <button className="btn btn-xs" aria-describedby={`org-${o.id}`}
                              onClick={() => onOpen(o.id)}>Open</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ScrollBox>
    </div>
  );
}
