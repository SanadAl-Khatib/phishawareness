import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { listServiceTokens, makeServiceToken, revokeServiceToken } from "../../api.js";
import { focusIsStill, useLatest } from "../../hooks.js";
import { SHOWN_ONCE, holdSecret } from "../../away.js";
import { localDate, localDateTime } from "../../time.js";
import { refusalText } from "../../twoStep.js";
import OwnCode, { useOwnCode } from "../OwnCode.jsx";
import ScrollBox from "../ScrollBox.jsx";

// Service tokens for the organisation's scripts (Phase 6a-1, Gate 1 Q4; org
// admins - the server refuses anyone else). A token opens only the endpoints
// of its scopes, only for this organisation, until it expires or is revoked.
// Making one needs a code of the administrator's own authenticator (OwnCode).
// It is in the answer that made it and nowhere else: shown once here, then
// forgotten ("Done"). The list never holds a token.
export const SCOPES = [
  ["events:write", "Send events", "POST .../events and .../events/csv - feeds simulation events in."],
  ["campaigns:link", "Link campaigns", "POST .../campaigns/{id}/link - ties a campaign to its GoPhish campaign."],
  ["scores:recompute", "Recompute scores", "POST .../recompute - recomputes every score from the events."],
];
const SCOPE_NAMES = Object.fromEntries(SCOPES.map(([id, name]) => [id, name]));
const MAX_DAYS = 365;
const blank = { name: "", scopes: [], days: String(MAX_DAYS) };
const BLOCKED = "Copying was blocked - the token is selected: press Ctrl+C (or Cmd+C).";

const described = (...ids) => ids.filter(Boolean).join(" ");

// the server's word (its clock - review FX16): this browser's clock can be off
const STATES = { active: "Active", revoked: "Revoked", expired: "Expired" };
const status = (t) => STATES[t.status];

export default function ServiceTokensPanel({ tenantId }) {
  const headId = useId();
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [said, setSaid] = useState("");             // what just happened (status region)
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(blank);
  const own = useOwnCode();
  const [wrong, setWrong] = useState({});           // field -> what is wrong with it
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");       // id of the token being revoked
  const [made, setMade] = useState(null);           // {name, token} - shown once
  // ... and never again after a return from the browser's cache: it leaves the page and memory then, and the panel
  // says so (Phase 8, G1b - away.js) - its line then takes the focus that was in what went (F58r-1: returned)
  useEffect(() => {
    if (!made) return undefined;
    return holdSecret(() => {
      setMade(null);
      setSaid(`${SHOWN_ONCE} If you did not copy it, revoke it below and make a new token.`);
      return message.current;
    });
  }, [made]);
  const [copied, setCopied] = useState("");         // "" | "yes" | "blocked"
  const latest = useLatest();
  const heading = useRef(null);
  const toggle = useRef(null);
  const firstField = useRef(null);
  const firstScope = useRef(null);
  const daysField = useRef(null);
  const tokenField = useRef(null);
  const message = useRef(null);
  useEffect(() => { if (showForm) firstField.current?.focus(); }, [showForm]);
  useEffect(() => {
    if (made) {
      tokenField.current?.focus();
      tokenField.current?.select();
    }
  }, [made]);

  const load = useCallback(() => {
    const current = latest();
    setErr("");
    return listServiceTokens(tenantId)
      .then((r) => current() && setRows(r))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const days = Number(form.days);
  // a field changed: its message goes (the others stay until they change too)
  const changed = (field) => setWrong(({ [field]: _gone, ...rest }) => rest);
  const change = (field, value) => {
    setForm({ ...form, [field]: value });
    changed(field);
  };
  // (the server keeps scopes in its own fixed order)
  const tick = (scope, on) => change("scopes",
    on ? [...form.scopes, scope] : form.scopes.filter((s) => s !== scope));

  // Checked when it is sent, never by a silently disabled button: each problem
  // is written at its field and the focus goes to the first (review FX8,
  // WCAG 3.3.1 / 3.3.2).
  function problems() {
    const found = {};
    if (!form.name.trim()) found.name = "Give the token a name - what uses it.";
    if (!form.scopes.length) found.scopes = "Tick at least one thing it may do.";
    if (!/^\d+$/.test(form.days.trim()) || days < 1 || days > MAX_DAYS) {
      found.days = `Enter whole days from 1 to ${MAX_DAYS}.`;
    }
    if (!own.typed) found.code = "Type the code your authenticator app shows now.";
    return found;
  }

  async function make(e) {
    e.preventDefault();
    if (busy) return;
    const found = problems();
    setWrong(found);
    if (found.name) return firstField.current?.focus();
    if (found.scopes) return firstScope.current?.focus();
    if (found.days) return daysField.current?.focus();
    if (found.code) return own.focus();
    const from = document.activeElement;
    setBusy(true); setErr(""); setSaid(""); setCopied(""); own.sending();
    try {
      const res = await makeServiceToken(tenantId, { name: form.name, scopes: form.scopes, expires_in_days: days },
                                         own.read());
      setMade({ name: res.name, token: res.token });
      setSaid(`Token "${res.name}" made. Copy it now - you will not see it again.`);
      setForm(blank); setShowForm(false); own.drop();
      load();
    } catch (ex) {
      setErr(refusalText(ex));
      own.refused(ex, from);
    } finally { setBusy(false); }
  }

  // Both outcomes are SAID (the status region), not only shown: a screen reader
  // seldom announces a button's new name, and a person who missed "blocked"
  // could press Done and lose the token (review FX7).
  async function copy() {
    try {
      await navigator.clipboard.writeText(made.token);
      setCopied("yes");
      setSaid("Copied to the clipboard. Keep it safe - you will not see it again.");
    } catch {
      setCopied("blocked");
      setSaid(BLOCKED);
      tokenField.current?.focus();      // which selects it (onFocus) for a copy by hand
    }
  }

  function done() {
    setMade(null);                  // forgotten: the token was only ever in this state
    setCopied("");
    setSaid("");
    toggle.current?.focus();
  }

  async function revoke(t) {
    if (rowBusy) return;
    if (!window.confirm(`Revoke "${t.name}"? Scripts that use it stop working at once.`)) return;
    const from = document.activeElement;
    setRowBusy(t.id); setErr(""); setSaid("");
    try {
      await revokeServiceToken(tenantId, t.id);
      await load();
      setSaid(`Revoked "${t.name}".`);
      if (focusIsStill(from)) message.current?.focus();
    } catch (ex) { setErr(ex.message); } finally { setRowBusy(""); }
  }

  return (
    <div className="panel">
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1} id={headId}>Service tokens for scripts</h2>
        <div className="section-actions">
          <button className="btn btn-xs" ref={toggle} aria-expanded={showForm} aria-controls="token-form"
                  onClick={() => { setShowForm((v) => !v); own.drop(); }}>
            {showForm ? "Cancel" : "+ New token"}
          </button>
        </div>
      </div>
      <div className="panel-body">
        <p className="faint int-intro">
          A script that sends events, links campaigns or recomputes scores uses a service token instead of a
          person's sign-in. It may do only what you tick, only for this organisation, and stops when it
          expires or is revoked. Scripts send it as <code>Authorization: Bearer &lt;token&gt;</code>.
        </p>
      </div>

      {showForm && (
        <form className="form-panel" id="token-form" onSubmit={make} noValidate>
          <div className="form-grid">
            <div className="form-field"><label htmlFor="token-name">Name</label>
              <input id="token-name" ref={firstField} required maxLength={80} value={form.name} autoComplete="off"
                     placeholder="e.g. Nightly event import" aria-invalid={wrong.name ? true : undefined}
                     aria-describedby={described("token-name-hint", wrong.name && "token-name-wrong")}
                     onChange={(e) => change("name", e.target.value)} />
              <span id="token-name-hint" className="faint" style={{ fontSize: 11 }}>What uses it.</span>
              {wrong.name && <span id="token-name-wrong" className="field-err">{wrong.name}</span>}</div>
            <div className="form-field"><label htmlFor="token-days">Expires after (days)</label>
              <input id="token-days" ref={daysField} type="number" min={1} max={MAX_DAYS} step={1} required
                     value={form.days} aria-invalid={wrong.days ? true : undefined}
                     aria-describedby={described("token-days-hint", wrong.days && "token-days-wrong")}
                     onChange={(e) => change("days", e.target.value)} />
              <span id="token-days-hint" className="faint" style={{ fontSize: 11 }}>1 to {MAX_DAYS}.</span>
              {wrong.days && <span id="token-days-wrong" className="field-err">{wrong.days}</span>}</div>
          </div>
          <fieldset className="scope-list">
            <legend>It may (tick at least one)</legend>
            {SCOPES.map(([id, name, what], i) => (
              <div key={id} className="scope-item">
                <input type="checkbox" id={`scope-${id}`} value={id} checked={form.scopes.includes(id)}
                       ref={i === 0 ? firstScope : undefined} aria-invalid={wrong.scopes ? true : undefined}
                       aria-describedby={described(`scope-${id}-what`, wrong.scopes && "token-scopes-wrong")}
                       onChange={(e) => tick(id, e.target.checked)} />
                <label htmlFor={`scope-${id}`}>{name}</label>
                <span id={`scope-${id}-what`} className="faint">{what}</span>
              </div>
            ))}
            {wrong.scopes && <span id="token-scopes-wrong" className="field-err">{wrong.scopes}</span>}
          </fieldset>
          <div className="form-grid" style={{ marginTop: 14 }}>
            <OwnCode id="token-code" own={own} errId="tokens-err" missing={wrong.code}
                     onChange={() => changed("code")} />
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" aria-disabled={busy || undefined}>
              {busy ? "Making..." : "Make token"}
            </button>
          </div>
        </form>
      )}

      {/* live regions present from the start: what appears in them is announced */}
      <div role="status" ref={message} tabIndex={-1} className={said ? "banner banner-ok" : undefined}>{said}</div>
      <div role="alert" id="tokens-err" className={err ? "banner banner-error" : undefined}>{err}</div>

      {made && (
        <div className="panel-body token-once">
          <label htmlFor="token-new" className="int-label">New service token</label>
          <div className="int-reveal">
            <input id="token-new" ref={tokenField} className="input mono" readOnly value={made.token}
                   aria-describedby={copied === "blocked" ? "token-blocked" : undefined}
                   onFocus={(e) => e.target.select()} />
            {/* named for what it copies, its word first and kept (C-LAST-2, A56c-7): the status region says it copied */}
            <button className="btn-ghost btn-sm" aria-label="Copy New service token" onClick={copy}>Copy</button>
            <button className="btn btn-xs" onClick={done}>Done</button>
          </div>
          {copied === "blocked" && <div className="faint" id="token-blocked">{BLOCKED}</div>}
          <div className="faint">
            A script sends it with every request: <code>Authorization: Bearer &lt;token&gt;</code>.
          </div>
        </div>
      )}

      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={headId}>
        {!rows && err ? (
          <div className="center-msg"><button className="btn" onClick={() => { heading.current?.focus(); load(); }}>Try again</button></div>
        ) : !rows ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : rows.length === 0 ? (
          <div className="center-msg">No service tokens yet.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th><th>It may</th><th>Made</th><th>Expires</th><th>Last used</th><th>Status</th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => {
                const state = status(t);
                const who = `token-${t.id}`;
                return (
                  <tr key={t.id}>
                    <th scope="row" className="name" id={who}>{t.name}</th>
                    <td>{t.scopes.map((s) => SCOPE_NAMES[s] || s).join(", ")}</td>
                    <td className="dim">{localDate(t.created_at)}{t.created_by ? ` by ${t.created_by}` : ""}</td>
                    <td className="dim">{localDate(t.expires_at)}</td>
                    <td className="dim">{t.last_used_at ? localDateTime(t.last_used_at) : "Never"}</td>
                    <td>{state}</td>
                    <td className="actions">
                      {state === "Active" && (
                        <button className="btn btn-xs btn-danger" aria-describedby={who}
                                aria-disabled={rowBusy ? true : undefined} onClick={() => revoke(t)}>
                          {rowBusy === t.id ? "Revoking..." : "Revoke"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </ScrollBox>
    </div>
  );
}
