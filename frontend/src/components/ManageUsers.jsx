import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  deleteUser, inviteUser, listUsers, resendInvite, sendResetLink, updateUser,
} from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { refusalText } from "../twoStep.js";
import CodeDialog from "./CodeDialog.jsx";
import OwnCode, { useOwnCode } from "./OwnCode.jsx";
import ResetTwoStep from "./ResetTwoStep.jsx";
import ScrollBox from "./ScrollBox.jsx";

// The console accounts of one organisation. People are INVITED: the emailed
// link lets them choose their own password - nobody is ever given one
// (Phase 5b). An invitation needs a code of the administrator's own
// authenticator (OwnCode); one sent again needs none: a code confirmed its
// address. A role that ranks higher than the account's present one needs a
// code too (CodeDialog); any other Save needs none. Organisation
// administrators are the super administrator's to manage (audit N7); nobody
// acts on their own account here. The table also says who has set two-step
// sign-in up (Phase 6b) - and an administrator can reset a lost one, behind
// a code of their own authenticator (ResetTwoStep).
const ROLE_NAMES = { org_admin: "Organisation admin", operator: "Operator", dept_viewer: "Department viewer" };
const RANKS = ["dept_viewer", "operator", "org_admin"];        // lowest first, as the server ranks them
const STATUS_NAMES = { invited: "Invited", active: "Active", disabled: "Disabled" };
const blank = { email: "", role: "operator", department_scope: "" };

export default function ManageUsers({ tenantId, currentEmail, role }) {
  const headId = useId();
  const roles = role === "super_admin" ? ["org_admin", "operator", "dept_viewer"] : ["operator", "dept_viewer"];
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [sent, setSent] = useState(null);           // {text, outbox} - the last email that went out
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(blank);
  const own = useOwnCode();
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");       // "<action>:<user id>" in progress
  const [editing, setEditing] = useState(null);     // {id, role, department_scope}
  const [raising, setRaising] = useState(null);     // the row in edit whose new, higher role waits for the code
  const [resetting, setResetting] = useState(null); // the row whose two-step sign-in is being reset
  const latest = useLatest();
  const heading = useRef(null);       // "Try again": the focus stays on the panel
  const toggle = useRef(null);         // "+ Invite user": the focus comes back here
  const firstField = useRef(null);
  const resetFrom = useRef(null);      // the row's button that opened the reset dialog
  const message = useRef(null);        // the status region: focus lands here when the
                                       // control used disappeared (a removed row)
  useEffect(() => { if (showForm) firstField.current?.focus(); }, [showForm]);
  // Row controls by key, and a focus move waiting for the next render: Edit
  // takes the focus to the role, Save / Cancel bring it back to Edit (FX9).
  const targets = useRef({});
  const focusNext = useRef(null);
  const target = (key) => (el) => {
    if (el) targets.current[key] = el;
    else delete targets.current[key];
  };
  useEffect(() => {
    const el = focusNext.current && targets.current[focusNext.current];
    if (el) { el.focus(); focusNext.current = null; }
  });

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
    const from = document.activeElement;
    setBusy(true); setErr(""); setSent(null); own.sending();
    try {
      const body = { email: form.email, role: form.role };
      if (form.role === "dept_viewer") body.department_scope = form.department_scope;
      const res = await inviteUser(tenantId, body, own.read());
      setSent({ text: `Invitation sent to ${res.email}.`, outbox: res.outbox });
      setForm(blank); setShowForm(false); own.drop();
      if (focusIsStill(from)) toggle.current?.focus();
      load();
    } catch (ex) {
      setErr(refusalText(ex));
      own.refused(ex, from);
    } finally { setBusy(false); }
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
  function startEditing(u) {
    if (rowBusy) return;
    focusNext.current = `role:${u.id}`;
    setEditing({ id: u.id, role: u.role, department_scope: u.department_scope || "" });
  }
  function stopEditing(id) {
    if (rowBusy) return;
    focusNext.current = `edit:${id}`;
    setEditing(null);
  }
  function reset(u) {
    if (rowBusy) return;
    if (!window.confirm(`Send a password reset link to ${u.email}? Their current password keeps `
                        + "working until they use the link.")) return;
    act(`reset:${u.id}`, async () => {
      const r = await sendResetLink(tenantId, u.id);
      setSent({ text: `Reset link sent to ${r.sent_to}.`, outbox: r.outbox });
    });
  }
  // Two-step sign-in: the dialog asks for the administrator's own code. Like
  // every action it starts clean.
  function askReset(u) {
    if (rowBusy) return;
    resetFrom.current = document.activeElement;
    setErr(""); setSent(null);
    setResetting(u);
  }
  async function resetDone() {
    const u = resetting;
    setResetting(null);          // the dialog goes: the focus is back on the row's button ...
    await load();                // ... which goes too - there is nothing to reset any more
    setSent({ text: `Two-step sign-in was reset for ${u.email}. They set it up again at their next sign-in.` });
    if (focusIsStill(resetFrom.current)) message.current?.focus();
  }
  function remove(u) {
    if (rowBusy) return;
    if (!window.confirm(`Remove ${u.email}? The account and any unused links go.`)) return;
    act(`delete:${u.id}`, async () => {
      const from = document.activeElement;
      await deleteUser(tenantId, u.id);
      await load();
      setSent({ text: `Removed ${u.email}.` });
      if (focusIsStill(from)) message.current?.focus();
    });
  }
  // what Save sends: a department only for a viewer; any other role clears it (never a stale one)
  const change = () => ({ role: editing.role,
                          department_scope: editing.role === "dept_viewer" ? editing.department_scope : "" });
  function save(u) {
    if (rowBusy) return;
    if (RANKS.indexOf(editing.role) > RANKS.indexOf(u.role)) {
      setErr(""); setSent(null);
      setRaising(u);
      return;
    }
    act(`edit:${u.id}`, async () => {
      const from = document.activeElement;
      try {
        await updateUser(tenantId, u.id, change());
      } catch (ex) {
        // a raise after all: the row was older than the account. Read again, the next Save asks for the code
        if (ex.status === 422) await load();
        throw ex;
      }
      if (focusIsStill(from)) focusNext.current = `edit:${u.id}`;
      setEditing(null);
      await load();
    });
  }
  async function raise(code) {
    const { id, email } = raising;
    const to = change();
    await updateUser(tenantId, id, to, code);       // refused: the dialog says it
    setRaising(null);            // the dialog goes: the focus is back on the row's Save ...
    act(`edit:${id}`, async () => {
      await load();              // ... which goes only then: the focus never passes over the top of the page
      if (focusIsStill(targets.current[`save:${id}`])) focusNext.current = `edit:${id}`;
      setEditing(null);
      setSent({ text: `The role of ${email} is now ${ROLE_NAMES[to.role]}.` });
    });
  }

  const needsDept = form.role === "dept_viewer" && !form.department_scope.trim();
  return (
    <div className="panel fade-in">
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1} id={headId}>Console users</h2>
        <div className="section-actions">
          <button className="btn btn-xs" ref={toggle} aria-expanded={showForm} aria-controls="invite-form"
                  onClick={() => { setShowForm((v) => !v); own.drop(); }}>
            {showForm ? "Cancel" : "+ Invite user"}
          </button>
        </div>
      </div>

      {showForm && (
        <form className="form-panel" id="invite-form" onSubmit={invite}>
          <div className="form-grid">
            <div className="form-field"><label htmlFor="invite-email">Email</label>
              <input id="invite-email" ref={firstField} required type="email" value={form.email} autoComplete="off"
                     onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
            <div className="form-field"><label htmlFor="invite-role">Role</label>
              <select id="invite-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
              </select></div>
            {form.role === "dept_viewer" && (
              <div className="form-field"><label htmlFor="invite-dept">Department</label>
                <input id="invite-dept" required aria-describedby="invite-dept-hint"
                       value={form.department_scope} maxLength={120} placeholder="e.g. Finance"
                       onChange={(e) => setForm({ ...form, department_scope: e.target.value })} />
                <span id="invite-dept-hint" className="faint" style={{ fontSize: 11 }}>
                  A department viewer sees only this department.</span></div>
            )}
            <OwnCode id="invite-code" own={own} errId="users-err" />
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" disabled={!form.email || needsDept || !own.typed}
                    aria-disabled={busy || undefined}>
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
          <> Development server: the email was saved as a file, not sent. The server console names the file.</>
        )}
      </div>
      <div role="alert" id="users-err" className={err ? "banner banner-error" : undefined}>{err}</div>

      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={headId}>
        {!rows && err ? (
          <div className="center-msg"><button className="btn" onClick={() => { heading.current?.focus(); load(); }}>Try again</button></div>
        ) : !rows ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Email</th><th>Role</th><th>Department</th><th>Status</th><th>Confirmed</th>
                <th>Two-step sign-in</th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => {
                const self = u.email === currentEmail;
                const edit = editing?.id === u.id ? editing : null;
                const who = `user-${u.id}`;              // the row header describes every button in the row
                const rowBtn = { "aria-describedby": who, "aria-disabled": rowBusy ? true : undefined };
                return (
                  <tr key={u.id}>
                    <th scope="row" className="name" id={who}>
                      {u.email}{self && <span className="faint" style={{ fontSize: 11 }}> - you</span>}
                    </th>
                    {edit ? (
                      <>
                        <td>
                          <select className="inline" aria-label={`Role of ${u.email}`} value={edit.role}
                                  ref={target(`role:${u.id}`)}
                                  onChange={(e) => setEditing({ ...edit, role: e.target.value })}>
                            {roles.map((r) => <option key={r} value={r}>{ROLE_NAMES[r]}</option>)}
                          </select>
                        </td>
                        <td>
                          {edit.role === "dept_viewer" ? (
                            <>
                              <input className="inline" aria-label={`Department of ${u.email}`} maxLength={120}
                                     required aria-describedby={`dept-hint-${u.id}`}
                                     value={edit.department_scope} placeholder="e.g. Finance"
                                     onChange={(e) => setEditing({ ...edit, department_scope: e.target.value })} />
                              {!edit.department_scope.trim() && (
                                <div id={`dept-hint-${u.id}`} className="faint" style={{ fontSize: 11 }}>
                                  Enter a department to save.</div>
                              )}
                            </>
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
                    <td>{u.two_step ? "Set up" : "Not set up"}</td>
                    <td className="actions">
                      {!manageable(u) ? (
                        !self && <span className="faint" style={{ fontSize: 11 }}>Managed by the super administrator</span>
                      ) : edit ? (
                        <>
                          <button key="save" className="btn btn-xs btn-primary" {...rowBtn}
                                  ref={target(`save:${u.id}`)} onClick={() => save(u)}
                                  disabled={edit.role === "dept_viewer" && !edit.department_scope.trim()}>
                            {rowBusy === `edit:${u.id}` ? "Saving..." : "Save"}</button>
                          <button key="cancel" className="btn btn-xs" {...rowBtn} onClick={() => stopEditing(u.id)}>
                            Cancel</button>
                        </>
                      ) : (
                        <>
                          <button key="edit" className="btn btn-xs" {...rowBtn} ref={target(`edit:${u.id}`)}
                                  onClick={() => startEditing(u)}>Edit</button>
                          {u.status === "invited" && (
                            <button key="resend" className="btn btn-xs" {...rowBtn} onClick={() => resend(u)}>
                              {rowBusy === `resend:${u.id}` ? "Resending..." : "Resend invitation"}</button>
                          )}
                          {u.status === "active" && (
                            <button key="reset" className="btn btn-xs" {...rowBtn} onClick={() => reset(u)}>
                              {rowBusy === `reset:${u.id}` ? "Sending..." : "Send reset link"}</button>
                          )}
                          {u.two_step && (
                            <button key="reset-two-step" className="btn btn-xs" {...rowBtn} onClick={() => askReset(u)}>
                              Reset two-step sign-in</button>
                          )}
                          <button key="remove" className="btn btn-xs btn-danger" {...rowBtn} onClick={() => remove(u)}>
                            {rowBusy === `delete:${u.id}` ? "Removing..." : "Remove"}</button>
                        </>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </ScrollBox>
      {raising && (
        <CodeDialog key={raising.id} title={`Raise the role of ${raising.email}?`} submit="Raise role"
                    busyWith="Raising..." work={raise} onCancel={() => setRaising(null)}>
          <strong>{raising.email}</strong> goes from {ROLE_NAMES[raising.role]} to {ROLE_NAMES[editing.role]}
          {raising.status === "active" && ", is signed out everywhere and signs in again with the new role"}.
        </CodeDialog>
      )}
      {resetting && (
        <ResetTwoStep key={resetting.id} tenantId={tenantId} user={resetting} onDone={resetDone}
                      onCancel={() => setResetting(null)} />
      )}
    </div>
  );
}
