import React, { useState } from "react";
import { login } from "../api.js";
import { useLatest, useTypedSecret } from "../hooks.js";
import AuthCard from "./AuthCard.jsx";

// Sign-in, first step: the password. A right one signs nobody in - it goes on
// (`onStep`, api.js login) to the second step: the authenticator's code, or
// setting two-step sign-in up (Phase 6b). Accounts come from first-run setup
// and invitations only - there are no demo logins any more (audit L8,
// decision F). `notice`: what to say above the form - good news ("ok") or
// plain information ("info", e.g. why a sign-in has to start again). It is
// told with the heading: the focus goes there as the form appears (AuthCard),
// and the heading is described by the notice - a screen reader says the
// heading, then the notice, once. It is no live region: one put into the page
// with its text is not announced as a rule, and one that were would say it a
// second time (the browser look's BD50-1, N904). The form is always drawn
// anew with its notice, so each one is told.
export default function Login({ onStep, initialEmail = "", notice = "", noticeKind = "ok", onForgot }) {
  const [email, setEmail] = useState(initialEmail);
  const password = useTypedSecret();             // in its field alone, never in the page's HTML (N3536)
  const [typed, setTyped] = useState(false);     // ... and here only whether one is typed
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  // an answer that comes once this screen has gone ("Forgot password?" was
  // chosen meanwhile) changes nothing (review FX11)
  const latest = useLatest();

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const current = latest();
    setErr("");
    setBusy(true);
    try {
      const step = await login(email, password.read());
      if (current()) onStep(step);
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" sub="Operator console for phishing-simulation risk analytics."
              describedBy={notice ? "signin-notice" : undefined}>
      <div id="signin-notice" className={notice ? `banner banner-${noticeKind} flush` : undefined}>{notice}</div>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="signin-email">Email</label>
          <input
            id="signin-email"
            required
            className="input"
            type="email"                /* strips surrounding spaces itself */
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
          />
        </div>
        <div className="field">
          <label htmlFor="signin-password">Password</label>
          <input
            id="signin-password"
            required
            className="input"
            type="password"
            ref={password.ref}
            onChange={(e) => setTyped(e.target.value !== "")}
            autoComplete="current-password"
          />
        </div>
        <button className="primary-btn" disabled={!email || !typed} aria-disabled={busy || undefined}>
          {busy ? <><span className="spinner" />Signing in...</> : "Sign in"}
        </button>
        <div className="err" role="alert">{err}</div>
      </form>
      <button type="button" className="link-btn" onClick={() => onForgot(email)}>
        Forgot password?
      </button>
      <div className="note">
        This console reads simulation event metadata - it never handles real credentials.
      </div>
    </AuthCard>
  );
}
