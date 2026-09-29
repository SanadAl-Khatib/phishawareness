import React, { useState } from "react";
import { login } from "../api.js";
import AuthCard from "./AuthCard.jsx";

// Sign-in. Accounts come from first-run setup and invitations only - there
// are no demo logins any more (audit L8, decision F).
export default function Login({ onSession, initialEmail = "", notice = "", onForgot }) {
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    setErr("");
    setBusy(true);
    try {
      onSession(await login(email, password));
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Sign in" sub="Operator console for phishing-simulation risk analytics.">
      {notice && <div className="banner banner-ok flush" role="status">{notice}</div>}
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
