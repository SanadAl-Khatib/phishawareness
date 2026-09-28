import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  DEV_OUTBOX_URL, deleteUser, inviteUser, listUsers, resendInvite, sendResetLink, updateUser,
} from "../api.js";
import { useLatest } from "../hooks.js";

// The console accounts of one organisation. People are INVITED: the emailed
// link lets them choose their own password - nobody is ever given one
// (Phase 5b). Organisation administrators are the super administrator's to
// manage (audit N7); nobody acts on their own account here.
const ROLE_NAMES = { org_admin: "Organisation admin", operator: "Operator", dept_viewer: "Department viewer" };
const STATUS_NAMES = { invited: "Invited", active: "Active", disabled: "Disabled" };
const blank = { email: "", role: "operator", department_scope: "" };

export default function ManageUsers({ tenantId, currentEmail, role }) {
  const roles = role === "super_admin" ? ["org_admin", "operator", "dept_viewer"] : ["operator", "dept_viewer"];
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [sent, setSent] = useState(null);           // {text, outbox} - the last email that went out
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");       // "<action>:<user id>" in progress
  const [editing, setEditing] = useState(null);     // {id, role, department_scope}
  const latest = useLatest();
  const toggle = useRef(null);         // "+ Invite user": the focus comes back here
  const firstField = useRef(null);
  const message = useRef(null);        // the status region: focus lands here when the
                                       // control used disappeared (a removed row)
  useEffect(() => { if (showForm) firstField.current?.focus(); }, [showForm]);

  const load = useCallback(() => {
    const current = latest();
    setErr("");
    return listUsers(tenantId)
      .then((r) => current() && setRows(r))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const manageable = (u) => u.email !== currentEmail && (role === "super_admin" || u.role !== "org_admin");

  async function invite(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(""); setSent(null);
    try {
      const body = { email: form.email, role: form.role };
      if (form.role === "dept_viewer") body.department_scope = form.department_scope;
      const res = await inviteUser(tenantId, body);
      setSent({ text: `Invitation sent to ${res.email}.`, outbox: res.outbox });
      setForm(blank); setShowForm(false);
      toggle.current?.focus();
      load();
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  }

  // One row action at a time; its answer (or refusal) goes to the banners.
  async function act(key, work) {
    if (rowBusy) return;
    setRowBusy(key); setErr(""); setSent(null);
    try { await work(); } catch (ex) { setErr(ex.message); } finally { setRowBusy(""); }
  }
  const resend = (u) => act(`resend:${u.id}`, async () => {
    const r = await resendInvite(tenantId, u.id);
    setSent({ text: `Invitation sent again to ${r.sent_to}.`, outbox: r.outbox });
  });
  function reset(u) {
    if (!window.confirm(`Send a password reset link to ${u.email}? Their current password keeps `
                        + "working until they use the link.")) return;
    act(`reset:${u.id}`, async () => {
      const r = await sendResetLink(tenantId, u.id);
      setSent({ text: `Reset link sent to ${r.sent_to}.`, outbox: r.outbox });
    });
  }
  function remove(u) {
    if (!window.confirm(`Remove ${u.email}? The account and any unused links go.`)) return;
    act(`delete:${u.id}`, async () => {
      await deleteUser(tenantId, u.id);
      await load();
      setSent({ text: `Removed ${u.email}.` });
      message.current?.focus();
    });
  }
  const save = () => act(`edit:${editing.id}`, async () => {
    // a department only for a viewer; any other role clears it (never a stale one)
    const department_scope = editing.role === "dept_viewer" ? editing.department_scope : "";
    await updateUser(tenantId, editing.id, { role: editing.role, department_scope });
    setEditing(null);
    await load();
  });

  const needsDept = form.role === "dept_viewer" && !form.department_scope.trim();
  return (
    <div className="panel fade-in">
      <div className="panel-head">
        <h2>Console users</h2>
        <div className="section-actions">
          <button className="btn btn-xs" ref={toggle} aria-expanded={showForm} aria-controls="invite-form"
                  onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Cancel" : "+ Invite user"}
          </button>
        </div>
      </div>

      {showForm && (
        <form className="form-panel" id="invite-form" onSubmit={invite}>
          <div className="form-grid">
            <div className="form-field"><label htmlFor="invite-email">Email</label>
              <input id="invite-email" ref={firstField} type="email" value={form.email} autoComplete="off"
                     onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="form-field"><label htmlFor="invite-role">Role</label>
              <select id="invite-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
              </select></div>
            {form.role === "dept_viewer" && (
              <div className="form-field"><label htmlFor="invite-dept">Department</label>
                <input id="invite-dept" value={form.department_scope} maxLength={120} placeholder="e.g. Finance"
                       onChange={(e) => setForm({ ...form, department_scope: e.target.value })} /></div>
            )}
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" disabled={!form.email || needsDept} aria-disabled={busy || undefined}>
              {busy ? "Sending..." : "Send invitation"}
            </button>
            <span className="faint" style={{ fontSize: 12 }}>
              They get an email with a link to choose their own password.
            </span>
          </div>
        </form>
      )}

      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={sent ? "banner banner-ok" : undefined}>
        {sent?.text}
        {sent?.outbox && (
          <> Development server: it is in the{" "}
            <a href={DEV_OUTBOX_URL} target="_blank" rel="noopener noreferrer">dev outbox</a>, not sent.</>
        )}
      </div>
      <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>

      <div className="panel-body" style={{ padding: 0, overflowX: "auto" }}>
        {!rows && err ? (
          <div className="center-msg"><button className="btn" onClick={load}>Try again</button></div>
        ) : !rows ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <table className="table">
            <thead>
              <tr><th>Email</th><th>Role</th><th>Department</th><th>Status</th><th>Confirmed</th><th></th></tr>
            </thead>
            <tbody>
              {rows.map((u) => {
                const self = u.email === currentEmail;
                const edit = editing?.id === u.id ? editing : null;
                return (
                  <tr key={u.id}>
                    <td className="name">{u.email}{self && <span className="faint" style={{ fontSize: 11 }}> - you</span>}</td>
                    {edit ? (
                      <>
                        <td>
                          <select className="inline" aria-label={`Role of ${u.email}`} value={edit.role}
                                  onChange={(e) => setEditing({ ...edit, role: e.target.value })}>
                            {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
                          </select>
                        </td>
                        <td>
                          {edit.role === "dept_viewer" ? (
                            <input className="inline" aria-label={`Department of ${u.email}`} maxLength={120}
                                   value={edit.department_scope} placeholder="e.g. Finance"
                                   onChange={(e) => setEditing({ ...edit, department_scope: e.target.value })} />
                          ) : "-"}
                        </td>
                      </>
                    ) : (
                      <>
                        <td>{ROLE_NAMES[u.role] || u.role}</td>
                        <td className="dim">{u.department_scope || "-"}</td>
                      </>
                    )}
                    <td>{STATUS_NAMES[u.status] || u.status}</td>
                    <td>{u.confirmed ? "Yes" : "No"}</td>
                    <td className="actions">
                      {!manageable(u) ? (
                        !self && <span className="faint" style={{ fontSize: 11 }}>Managed by the super administrator</span>
                      ) : edit ? (
                        <>
                          <button className="btn btn-xs btn-primary" onClick={save}
                                  disabled={!!rowBusy || (edit.role === "dept_viewer" && !edit.department_scope.trim())}>
                            {rowBusy === `edit:${u.id}` ? "..." : "Save"}</button>
                          <button className="btn btn-xs" disabled={!!rowBusy} onClick={() => setEditing(null)}>Cancel</button>
                        </>
                      ) : (
                        <>
                          <button className="btn btn-xs" disabled={!!rowBusy}
                                  onClick={() => setEditing({ id: u.id, role: u.role, department_scope: u.department_scope || "" })}>
                            Edit</button>
                          {u.status === "invited" && (
                            <button className="btn btn-xs" disabled={!!rowBusy} onClick={() => resend(u)}>
                              {rowBusy === `resend:${u.id}` ? "..." : "Resend invitation"}</button>
                          )}
                          {u.status === "active" && (
                            <button className="btn btn-xs" disabled={!!rowBusy} onClick={() => reset(u)}>
                              {rowBusy === `reset:${u.id}` ? "..." : "Send reset link"}</button>
                          )}
                          <button className="btn btn-xs btn-danger" disabled={!!rowBusy} onClick={() => remove(u)}>
                            {rowBusy === `delete:${u.id}` ? "..." : "Remove"}</button>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
