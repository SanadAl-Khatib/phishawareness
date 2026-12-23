import React, { useEffect, useRef, useState } from "react";
import { cancelSignIn, sendCode } from "../api.js";
import { focusIsStill, useTypedSecret } from "../hooks.js";
import { finishBy, refusalText, signInOver } from "../twoStep.js";
import AuthCard from "./AuthCard.jsx";

// Sign-in, second step (Phase 6b): the code the person's authenticator app
// shows now - or, without the phone, one of their recovery codes. Nobody is
// signed in until the server accepts it. `step`: what the password step
// answered (api.js login: {email, expires_at}). `onSignedIn(profile,
// {recoveryCodesLeft})`; `onStartAgain(why)`: this sign-in is over - the
// password comes first again; `onCancel()`: another account is to sign in.
// What is typed is in the field alone, never in the page's HTML: a recovery
// code typed and not sent stays good (Phase 9c, F-c; N3536).
export default function CodeStep({ step, onSignedIn, onStartAgain, onCancel }) {
  const [recovery, setRecovery] = useState(false);
  const code = useTypedSecret();
  const [typed, setTyped] = useState(false);     // whether there is one to send, and no more of it
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  // once the other kind of code was chosen, the focus goes to the field (not
  // when the screen opens: its heading has it then - AuthCard)
  const switched = useRef(false);
  useEffect(() => {
    if (switched.current) code.focus();
  }, [recovery, code]);

  async function submit(e) {
    e.preventDefault();
    const sent = code.read();
    if (busy || leaving || !sent.trim()) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      const { profile, recoveryCodesLeft } = await sendCode(sent);
      onSignedIn(profile, { recoveryCodesLeft });
    } catch (ex) {
      const over = signInOver(ex);
      if (over !== null) {
        onStartAgain(over);
        return;
      }
      setErr(refusalText(ex, { recovery }));
      // each code works once: the next try is the app's next code (a recovery
      // code stays, to be corrected)
      if (ex.code === "wrong_code" && !recovery) {
        code.empty();
        setTyped(false);
      }
      if (focusIsStill(from)) code.focus();
    } finally {
      setBusy(false);
    }
  }

  function otherKind() {
    if (busy || leaving) return;
    switched.current = true;
    setRecovery(!recovery);
    code.empty();
    setTyped(false);
    setErr("");
  }

  // the password form is offered only once the server has answered: its
  // answer clears this sign-in's cookies (api.js cancelSignIn)
  async function leave() {
    if (busy || leaving) return;
    setLeaving(true);
    await cancelSignIn();
    onCancel();
  }

  const waiting = busy || leaving || undefined;
  return (
    <AuthCard
      title="Enter your code"
      sub={`Signing in as ${step.email}. ${recovery
        ? "Type one of your recovery codes instead of the code from your authenticator app."
        : "Open your authenticator app and type the 6-digit code it shows for PhishAwareness."}`}
    >
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="signin-code">{recovery ? "Recovery code" : "Code from your authenticator app"}</label>
          <input
            id="signin-code"
            ref={code.ref}
            required
            className="input mono"
            maxLength={64}
            onChange={(e) => setTyped(!!e.target.value.trim())}
            {...(recovery
              ? { autoComplete: "off", autoCapitalize: "characters", spellCheck: false }
              : { autoComplete: "one-time-code", inputMode: "numeric" })}
            aria-describedby={`${recovery ? "signin-code-hint " : ""}signin-code-err signin-code-deadline`}
          />
          {recovery && (
            <div id="signin-code-hint" className="field-hint">
              One of the codes you saved when you set up two-step sign-in. Each works once.
            </div>
          )}
          {/* until when: with the field, where it is read out - not the card's last line (review FX6) */}
          <div id="signin-code-deadline" className="field-hint">{finishBy(step)}</div>
        </div>
        <button className="primary-btn" disabled={!typed} aria-disabled={waiting}>
          {busy ? <><span className="spinner" />Checking...</> : "Sign in"}
        </button>
        {/* read with the field too: the focus goes back to it after a refusal */}
        <div className="err" role="alert" id="signin-code-err">{err}</div>
      </form>
      <div className="auth-links">
        <button type="button" className="link-btn" onClick={otherKind} aria-disabled={waiting}>
          {recovery ? "Use your authenticator app" : "Use a recovery code"}
        </button>
        <button type="button" className="link-btn" onClick={leave} aria-disabled={waiting}>
          {leaving ? "Leaving..." : "Use another account"}
        </button>
      </div>
    </AuthCard>
  );
}
