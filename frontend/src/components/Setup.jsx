import React, { useState } from "react";
import { startSetup } from "../api.js";
import AuthCard from "./AuthCard.jsx";

// First-run setup (audit N6): the one-time code printed in the server console
// proves the visitor runs this server; the super administrator's address then
// receives a link to choose the password. The same screen serves a recovery
// (`python -m app.admin_recovery`) - existing accounts can still sign in.
export default function Setup({ onSignIn }) {
  const [code, setCode] = useState("");
  const [email, setEmail] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [started, setStarted] = useState(null);     // {sent_to, expires_hours, outbox}

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    setErr("");
    setBusy(true);
    try {
      setStarted(await startSetup(code, email));
    } catch (ex) {
      if (ex.status === 404) onSignIn("Setup is already complete - sign in.");
      else setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  if (started) {
    const hours = started.expires_hours === 1 ? "1 hour" : `${started.expires_hours} hours`;
    return (
      // said with the heading, where the focus goes, which it describes - once; no live region (BD50-1's way, J2)
      <AuthCard title="Check your email" describedBy="setup-sent-text">
        <div id="setup-sent-text" className="banner banner-ok flush">
          We sent a link to {started.sent_to}. Open it to choose the super administrator's
          password - it works for {hours}.
        </div>
        {/* no link to the viewer (/dev/outbox): it is off unless switched on, and refuses a click from another page */}
        {started.outbox && (
          <div className="note">
            This is a development server: the email was saved as a file, not sent. The server console names the file.
            Open it in a text editor, copy the link and paste it into the address bar.
          </div>
        )}
        <button type="button" className="link-btn" onClick={() => setStarted(null)}>
          Use a different address
        </button>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Set up PhishAwareness"
      sub="This server has no administrator yet. Enter the setup code printed in the server console when it started, and the address of the super administrator."
    >
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="setup-code">Setup code</label>
          <input
            id="setup-code"
            required
            className="input mono"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder="XXXX-XXXX-XXXX-XXXX"
            autoComplete="one-time-code"
            autoCapitalize="characters"
            spellCheck={false}
          />
        </div>
        <div className="field">
          <label htmlFor="setup-email">Super administrator's email</label>
          <input
            id="setup-email"
            required
            className="input"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="email"
          />
        </div>
        <button className="primary-btn" disabled={!code.trim() || !email} aria-disabled={busy || undefined}>
          {busy ? <><span className="spinner" />Sending...</> : "Send the setup link"}
        </button>
        <div className="err" role="alert">{err}</div>
      </form>
      <button type="button" className="link-btn" onClick={() => onSignIn("")}>
        Sign in instead
      </button>
    </AuthCard>
  );
}
