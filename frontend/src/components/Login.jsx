import React, { useEffect, useState } from "react";
import { login } from "../api.js";
import { useLatest } from "../hooks.js";
import AuthCard from "./AuthCard.jsx";

// Sign-in, first step: the password. A right one signs nobody in - it goes on
// (`onStep`, api.js login) to the second step: the authenticator's code, or
// setting two-step sign-in up (Phase 6b). Accounts come from first-run setup
// and invitations only - there are no demo logins any more (audit L8,
// decision F). `notice`: what to say above the form - good news ("ok") or
// plain information ("info", e.g. why a sign-in has to start again).
export default function Login({ onStep, initialEmail = "", notice = "", noticeKind = "ok", onForgot }) {
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // filled just after the screen is up: a live region announces what APPEARS in it
  const [said, setSaid] = useState("");
  useEffect(() => { setSaid(notice); }, [notice]);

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
      const step = await login(email, password);
      if (current()) onStep(step);
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" sub="Operator console for phishing-simulation risk analytics.">
      <div role="status" className={said ? `banner banner-${noticeKind} flush` : undefined}>{said}</div>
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
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
          />
        </div>
        <button className="primary-btn" disabled={!email || !password} aria-disabled={busy || undefined}>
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
