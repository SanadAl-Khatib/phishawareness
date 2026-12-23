import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { listRoster, createEmployee, deleteEmployee, importRoster, updateEmployee } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { ended } from "../sentence.js";
import ScrollBox from "./ScrollBox.jsx";

const SENIORITY = ["", "Staff", "Manager", "Director", "Exec"];
const SAID_AT_ONCE = 3;        // skipped rows of an import named in its message; the rest open under it
const blank = { full_name: "", email: "", department: "", job_title: "", manager_email: "", seniority_level: "" };

export default function ManageRoster({ tenantId }) {
  const ids = useId();            // each label tied to its field (FR1, RA4)
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOkText] = useState("");
  const [skipped, setSkipped] = useState(null);   // of the import that `ok` tells of: {all, said} - how many, and what the server names
  const [showForm, setShowForm] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");   // "<action>:<employee id>" in progress - one row action at a time
  const fileRef = useRef();
  const heading = useRef(null);       // "Try again": the focus stays on the panel
  const addToggle = useRef(null);     // the forms' own buttons: the focus comes back to them when a form closes
  const importToggle = useRef(null);
  const message = useRef(null);       // the status region: the focus lands here when the row used is gone
  const latest = useLatest();

  const load = useCallback(() => {
    setErr("");
    const current = latest();
    return listRoster(tenantId)
      .then((r) => current() && setRows(r))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const setOk = (text, rows = null) => { setOkText(text); setSkipped(rows); };   // the list goes with its message

  // Busy controls are aria-disabled, never disabled - a disabled control drops the keyboard focus to the page body
  // (RA15, FX9's rule): each handler refuses while its work is on the way.
  async function submit() {
    if (busy) return;
    const from = document.activeElement;
    setBusy(true); setErr(""); setOk("");
    try {
      const body = { ...form };
      Object.keys(body).forEach((k) => body[k] === "" && (body[k] = k === "seniority_level" ? null : body[k]));
      await createEmployee(tenantId, { ...body, seniority_level: form.seniority_level || null,
        manager_email: form.manager_email || null });
      setForm(blank); setShowForm(false); setOk("Employee added.");
      if (focusIsStill(from)) addToggle.current?.focus();      // the form and its button are gone
      load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  async function doImport() {
    if (busy) return;
    const file = fileRef.current?.files?.[0];
    if (!file) { setErr("Choose a CSV file first."); return; }
    const from = document.activeElement;
    setBusy(true); setErr(""); setOk("");
    try {
      const res = await importRoster(tenantId, file);
      const said = res.errors || [];
      const more = res.skipped - SAID_AT_ONCE;
      setOk(`Imported: ${res.created} created, ${res.updated} updated, ${res.skipped} skipped.`
        + (said.length ? ` First issues: ${said.slice(0, SAID_AT_ONCE).join("; ")}` : "")
        + (more > 0 ? `; and ${more} more.` : ""), more > 0 ? { all: res.skipped, said } : null);
      setShowImport(false);
      if (focusIsStill(from)) importToggle.current?.focus();
      load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  // Departed people (set by directory sync, or here) keep their history but
  // drop out of scores, dashboards, targeting and the portal.
  async function changeActive(e, active) {
    if (rowBusy) return;
    if (!active && !window.confirm(`Mark ${e.full_name} as departed? Their history is kept, but they leave scores, dashboards and targeting.`)) return;
    setRowBusy(`active:${e.id}`); setErr(""); setOk("");
    try {
      await updateEmployee(tenantId, e.id, { active });
      setOk(active ? `${e.full_name} is active again - recompute to score them.` : `${e.full_name} marked as departed.`);
      await load();
    } catch (x) { setErr(x.message); } finally { setRowBusy(""); }
  }

  async function remove(eid, name) {
    if (rowBusy) return;
    if (!window.confirm(`Remove ${name} and all their event history?`)) return;
    const from = document.activeElement;
    setRowBusy(`delete:${eid}`); setErr(""); setOk("");
    try {
      await deleteEmployee(tenantId, eid);
      await load();
      setOk(ended(`Removed ${name}`));
      if (focusIsStill(from)) message.current?.focus();      // its row is gone: the line that says so
    } catch (e) { setErr(e.message); } finally { setRowBusy(""); }
  }

  return (
    <div className="panel fade-in">
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1} id={`${ids}-head`}>Employees {rows ? <span className="faint" style={{ fontWeight: 400 }}>- {rows.length}</span> : null}</h2>
        <div className="section-actions">
          <button className="btn btn-xs" ref={addToggle} onClick={() => { setShowForm((v) => !v); setShowImport(false); }}>
            {showForm ? "Cancel" : "+ Add employee"}
          </button>
          <button className="btn btn-xs" ref={importToggle} onClick={() => { setShowImport((v) => !v); setShowForm(false); }}>
            {showImport ? "Cancel" : <><span aria-hidden="true">⬆ </span>Import CSV</>}
          </button>
        </div>
      </div>

      {showForm && (
        <div className="form-panel">
          <div className="form-grid">
            <div className="form-field"><label htmlFor={`${ids}-1`}>Full name</label>
              <input id={`${ids}-1`} value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></div>
            <div className="form-field"><label htmlFor={`${ids}-2`}>Email</label>
              <input id={`${ids}-2`} type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="form-field"><label htmlFor={`${ids}-3`}>Department</label>
              <input id={`${ids}-3`} value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} /></div>
            <div className="form-field"><label htmlFor={`${ids}-4`}>Job title</label>
              <input id={`${ids}-4`} value={form.job_title} onChange={(e) => setForm({ ...form, job_title: e.target.value })} /></div>
            <div className="form-field"><label htmlFor={`${ids}-5`}>Manager email (optional)</label>
              <input id={`${ids}-5`} value={form.manager_email} onChange={(e) => setForm({ ...form, manager_email: e.target.value })} /></div>
            <div className="form-field"><label htmlFor={`${ids}-6`}>Seniority (optional)</label>
              <select id={`${ids}-6`} value={form.seniority_level} onChange={(e) => setForm({ ...form, seniority_level: e.target.value })}>
                {SENIORITY.map((s) => <option key={s} value={s}>{s || "-"}</option>)}
              </select></div>
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" disabled={!form.full_name || !form.email || !form.department || !form.job_title}
                    aria-disabled={busy || undefined} onClick={submit}>
              {busy ? "Adding..." : "Add employee"}
            </button>
          </div>
        </div>
      )}

      {showImport && (
        <div className="form-panel">
          <div className="import-hint">
            CSV columns: <code>full_name</code>, <code>email</code>, <code>department</code>, <code>job_title</code>,
            and optionally <code>manager_email</code>, <code>seniority_level</code>. Existing rows (matched by email) are updated.
          </div>
          <div className="file-row">
            <label className="sr-only" htmlFor={`${ids}-csv`}>CSV file of employees</label>
            <input id={`${ids}-csv`} ref={fileRef} type="file" accept=".csv,text/csv" />
            <button className="btn btn-primary" aria-disabled={busy || undefined} onClick={doImport}>
              {busy ? "Importing..." : "Import"}
            </button>
          </div>
        </div>
      )}

      {/* live regions present from the start: what appears in them is said (RA15) */}
      <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>
      <div role="status" ref={message} tabIndex={-1} className={ok ? "banner banner-ok" : undefined}>{ok}</div>
      {skipped && (
        <details className="skipped-rows">
          <summary>
            {skipped.all > skipped.said.length ? `The first ${skipped.said.length} of ${skipped.all}` : `All ${skipped.all}`} skipped rows
          </summary>
          <ul>{skipped.said.map((row) => <li key={row}>{row}</li>)}</ul>
        </details>
      )}

      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={`${ids}-head`}>
        {/* a first read that failed (O4: one of another shape too): a way to try again, as Users and Tokens have */}
        {!rows && err ? (
          <div className="center-msg"><button className="btn" onClick={() => { heading.current?.focus(); load(); }}>Try again</button></div>
        ) : !rows ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <table className="table">
            <thead>
              <tr><th>Name</th><th>Email</th><th>Department</th><th>Title</th><th>Seniority</th><th><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody>
              {rows.map((e) => {
                const departed = e.active === false;
                const changing = rowBusy === `active:${e.id}`;
                const words = departed ? (changing ? "Reactivating..." : "Reactivate")
                  : (changing ? "Marking departed..." : "Mark departed");
                return (
                  <tr key={e.id}>
                    {/* the row's header: it describes Remove (A-16, as Users' rows) */}
                    <th scope="row" className="name" id={`${ids}-e-${e.id}`}>{e.full_name}{departed && <>{" "}<span className="chip" style={{ marginLeft: 6 }}>inactive</span></>}</th>
                    <td className="dim mono" style={{ fontSize: 12 }}>{e.email}</td>
                    <td className="dim">{e.department}</td>
                    <td className="dim">{e.job_title}</td>
                    <td className="dim">{e.seniority_level || "-"}</td>
                    <td className="actions">
                      <button className="btn btn-xs" aria-disabled={rowBusy ? true : undefined}
                              onClick={() => changeActive(e, departed)}
                              aria-label={`${words}: ${e.full_name}`}>   {/* its words first (2.5.3) */}
                        {words}
                      </button>
                      <button className="btn btn-xs btn-danger" aria-disabled={rowBusy ? true : undefined}
                              aria-describedby={`${ids}-e-${e.id}`} onClick={() => remove(e.id, e.full_name)}>
                        {rowBusy === `delete:${e.id}` ? "Removing..." : "Remove"}</button>
                    </td>
                  </tr>
                );
              })}
              {!rows.length && (
                <tr><td colSpan={6} className="faint" style={{ textAlign: "center", padding: 28 }}>
                  No employees yet. Add one or import a CSV.
                </td></tr>
              )}
            </tbody>
          </table>
        )}
      </ScrollBox>
    </div>
  );
}
