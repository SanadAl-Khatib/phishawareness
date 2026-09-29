import React, { useEffect, useRef, useState } from "react";
import { forgotPassword } from "../api.js";
import AuthCard from "./AuthCard.jsx";

// "Forgot password?" The server answers the same whether or not the address
// has an account (it never says which) - the console shows that answer as it is.
export default function ForgotPassword({ initialEmail = "", onBack }) {
  const [email, setEmail] = useState(initialEmail);
  const [answer, setAnswer] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const answerBox = useRef(null);
  // the form goes away with the answer: the focus goes to the answer
  useEffect(() => { if (answer) answerBox.current?.focus(); }, [answer]);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    setErr("");
    setBusy(true);
    try {
      setAnswer((await forgotPassword(email)).message);
    } catch (ex) {
      setErr(ex.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title="Forgot your password?"
      sub="Enter the address you sign in with. If it has an account, it gets an email with a link to choose a new password."
    >
      {/* a live region present from the start: an answer that appears in it is announced */}
      <div role="status" ref={answerBox} tabIndex={-1}
           className={answer ? "banner banner-ok flush" : undefined}>{answer}</div>
      {!answer && (
        <form onSubmit={submit}>
          <div className="field">
            <label htmlFor="forgot-email">Email</label>
            <input
              id="forgot-email"
              required
              className="input"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="username"
            />
          </div>
          <button className="primary-btn" disabled={!email} aria-disabled={busy || undefined}>
            {busy ? <><span className="spinner" />Sending...</> : "Send reset link"}
          </button>
          <div className="err" role="alert">{err}</div>
        </form>
      )}
      <button type="button" className="link-btn" onClick={() => onBack(email)}>
        Back to sign in
      </button>
    </AuthCard>
  );
}
