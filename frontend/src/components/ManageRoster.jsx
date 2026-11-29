import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { listRoster, createEmployee, deleteEmployee, importRoster, updateEmployee } from "../api.js";
import { useLatest } from "../hooks.js";

const SENIORITY = ["", "Staff", "Manager", "Director", "Exec"];
const blank = { full_name: "", email: "", department: "", job_title: "", manager_email: "", seniority_level: "" };

export default function ManageRoster({ tenantId }) {
  const ids = useId();            // each label tied to its field (FR1, RA4)
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");   // id of the row being changed
  const fileRef = useRef();
  const heading = useRef(null);       // "Try again": the focus stays on the panel
  const latest = useLatest();

  const load = useCallback(() => {
    setErr("");
    const current = latest();
    return listRoster(tenantId)
      .then((r) => current() && setRows(r))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  async function submit() {
    setBusy(true); setErr(""); setOk("");
    try {
      const body = { ...form };
      Object.keys(body).forEach((k) => body[k] === "" && (body[k] = k === "seniority_level" ? null : body[k]));
      await createEmployee(tenantId, { ...body, seniority_level: form.seniority_level || null,
        manager_email: form.manager_email || null });
      setForm(blank); setShowForm(false); setOk("Employee added."); load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  async function doImport() {
    const file = fileRef.current?.files?.[0];
    if (!file) { setErr("Choose a CSV file first."); return; }
    setBusy(true); setErr(""); setOk("");
    try {
      const res = await importRoster(tenantId, file);
      setOk(`Imported: ${res.created} created, ${res.updated} updated, ${res.skipped} skipped.`
        + (res.errors?.length ? ` First issues: ${res.errors.slice(0, 3).join("; ")}` : ""));
      setShowImport(false); load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  // Departed people (set by directory sync, or here) keep their history but
  // drop out of scores, dashboards, targeting and the portal.
  async function changeActive(e, active) {
    if (!active && !window.confirm(`Mark ${e.full_name} as departed? Their history is kept, but they leave scores, dashboards and targeting.`)) return;
    setRowBusy(e.id); setErr(""); setOk("");
    try {
      await updateEmployee(tenantId, e.id, { active });
      setOk(active ? `${e.full_name} is active again - recompute to score them.` : `${e.full_name} marked as departed.`);
      await load();
    } catch (x) { setErr(x.message); } finally { setRowBusy(""); }
  }

  async function remove(eid, name) {
    if (!window.confirm(`Remove ${name} and all their event history?`)) return;
    setRowBusy(eid); setErr(""); setOk("");
    try { await deleteEmployee(tenantId, eid); await load(); }
    catch (e) { setErr(e.message); } finally { setRowBusy(""); }
  }

  return (
    <div className="panel fade-in">
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1}>Employees {rows ? <span className="faint" style={{ fontWeight: 400 }}>- {rows.length}</span> : null}</h2>
        <div className="section-actions">
          <button className="btn btn-xs" onClick={() => { setShowForm((v) => !v); setShowImport(false); }}>
            {showForm ? "Cancel" : "+ Add employee"}
          </button>
          <button className="btn btn-xs" onClick={() => { setShowImport((v) => !v); setShowForm(false); }}>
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
            <button className="btn btn-primary" disabled={busy || !form.full_name || !form.email || !form.department || !form.job_title} onClick={submit}>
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
            <button className="btn btn-primary" disabled={busy} onClick={doImport}>
              {busy ? "Importing..." : "Import"}
            </button>
          </div>
        </div>
      )}

      {err && <div className="banner banner-error">{err}</div>}
      {ok && <div className="banner banner-ok">{ok}</div>}

      <div className="panel-body scroll-x" style={{ padding: 0 }}>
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
              {rows.map((e) => (
                <tr key={e.id}>
                  <td className="name">{e.full_name}{e.active === false && <>{" "}<span className="chip" style={{ marginLeft: 6 }}>inactive</span></>}</td>
                  <td className="dim mono" style={{ fontSize: 12 }}>{e.email}</td>
                  <td className="dim">{e.department}</td>
                  <td className="dim">{e.job_title}</td>
                  <td className="dim">{e.seniority_level || "-"}</td>
                  <td className="actions">
                    <button className="btn btn-xs" disabled={!!rowBusy} onClick={() => changeActive(e, e.active === false)}
                            aria-label={`${e.active === false ? "Reactivate" : "Mark departed"}: ${e.full_name}`}>   {/* its words first (2.5.3) */}
                      {e.active === false ? "Reactivate" : "Mark departed"}
                    </button>
                    <button className="btn btn-xs btn-danger" disabled={!!rowBusy}
                            onClick={() => remove(e.id, e.full_name)}>{rowBusy === e.id ? "..." : "Remove"}</button>
                  </td>
                </tr>
              ))}
              {!rows.length && (
                <tr><td colSpan={6} className="faint" style={{ textAlign: "center", padding: 28 }}>
                  No employees yet. Add one or import a CSV.
                </td></tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
