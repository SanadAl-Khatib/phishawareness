import React, { useCallback, useEffect, useRef, useState } from "react";
import { cancelSignIn, confirmTwoStep, startTwoStep } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { KEY_CHANGED, finishBy, refusalText, signInOver } from "../twoStep.js";
import AuthCard from "./AuthCard.jsx";
import TwoStepKey from "./TwoStepKey.jsx";

// Sign-in, second step for an account without an authenticator (Phase 6b;
// decision "2FA": every account must have one): the server gives the key -
// the same one however often this sign-in asks - the person adds it to their
// authenticator app and proves it with a code the app made. Then they are
// signed in and get their recovery codes (`onSetUp(profile, codes)`).
// `step`: what the password step answered ({email, expires_at});
// `onStartAgain(why)`: this sign-in is over - the password comes first again;
// `onCancel()`: another account is to sign in.
export default function SetUpTwoStep({ step, onSetUp, onStartAgain, onCancel }) {
  const [key, setKey] = useState(null);           // {secret, qr}: what the app needs
  const [loadErr, setLoadErr] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const field = useRef(null);
  const heading = useRef(null);
  const latest = useLatest();
  const over = useRef(onStartAgain);              // whatever render it is when an answer comes
  over.current = onStartAgain;

  const load = useCallback(() => {
    const current = latest();
    setLoadErr("");
    return startTwoStep()
      .then((k) => current() && setKey(k))
      .catch((e) => {
        if (!current()) return;
        const ended = signInOver(e);
        if (ended !== null) over.current(ended);
        else setLoadErr(e.message);
      });
  }, [latest]);
  useEffect(() => { load(); }, [load]);

  async function submit(e) {
    e.preventDefault();
    if (busy || leaving || !code.trim()) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      const { profile, recoveryCodes } = await confirmTwoStep(code);
      onSetUp(profile, recoveryCodes);
    } catch (ex) {
      const ended = signInOver(ex);
      if (ended !== null) {
        onStartAgain(ended);
        return;
      }
      setErr(ex.code === "no_secret" ? KEY_CHANGED : refusalText(ex));
      if (ex.code === "wrong_code" || ex.code === "no_secret") setCode("");
      // the key on screen is not the one waiting any more (another sign-in to
      // this account asked for one): show the one that is
      if (ex.code === "no_secret") load();
      if (focusIsStill(from)) field.current?.focus();
    } finally {
      setBusy(false);
    }
  }

  // the password form is offered only once the server has answered (CodeStep)
  async function leave() {
    if (busy || leaving) return;
    setLeaving(true);
    await cancelSignIn();
    onCancel();
  }

  const waiting = busy || leaving || undefined;
  const said = loadErr || err;
  // until when: straight after the heading, before the work starts - not the
  // card's last line (review FX6)
  const until = finishBy(step);
  return (
    <AuthCard
      heading={heading}
      title="Set up two-step sign-in"
      sub={`Signing in as ${step.email}. Every account signs in with its password and a code from an `
           + `authenticator app on your phone - this account has none yet.${until && ` ${until}`}`}
    >
      {!key && !loadErr && (
        <div className="center-msg" role="status"><span className="spinner" />Loading...</div>
      )}
      {key && (
        <form onSubmit={submit}>
          <ol className="steps">
            <li>
              Install an authenticator app on your phone if you have none (for example Google
              Authenticator, Microsoft Authenticator or Aegis).
            </li>
            <li>
              In the app, add an account and scan this QR code. If the app still has a PhishAwareness
              entry from an earlier try that was not finished, delete it first - its codes do not work.
              <TwoStepKey secret={key.secret} qr={key.qr} />
            </li>
            <li>Type the 6-digit code the app now shows for PhishAwareness.</li>
          </ol>
          <div className="field">
            <label htmlFor="setup-code">Code the app shows</label>
            <input
              id="setup-code"
              ref={field}
              required
              className="input mono"
              maxLength={64}
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              aria-describedby="setup-code-err"
            />
          </div>
          <button className="primary-btn" disabled={!code.trim()} aria-disabled={waiting}>
            {busy ? <><span className="spinner" />Checking...</> : "Finish setting up"}
          </button>
        </form>
      )}
      {/* one live region, present from the start, for whatever was refused */}
      <div className="err" role="alert" id="setup-code-err">{said}</div>
      {/* it goes when pressed: the focus is handed to the heading first (review FX4) */}
      {loadErr && (
        <button type="button" className="primary-btn" onClick={() => { heading.current?.focus(); load(); }}>
          Try again
        </button>
      )}
      <div className="auth-links">
        <button type="button" className="link-btn" onClick={leave} aria-disabled={waiting}>
          {leaving ? "Leaving..." : "Use another account"}
        </button>
      </div>
    </AuthCard>
  );
}
