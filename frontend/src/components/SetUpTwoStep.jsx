import React, { useCallback, useEffect, useRef, useState } from "react";
import { cancelSignIn, confirmTwoStep, sessionProof, signOutLeft, startTwoStep } from "../api.js";
import { LEFT_SET_UP_IN, LEFT_SET_UP_OUT, isLeft, leftSays } from "../away.js";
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
//
// N2408 (the security review's S59-1, the fronts' F59r-4 - the portal's rule, FX131): a "Finish setting up" answered
// after this page has left the sign-in - covered for good at `pagehide` (also one that led nowhere: nothing unmounts
// then) or dropped at a return - or after its screen was replaced (an account link's page took the tab) is never
// taken: nothing is drawn, and the session that answer set in the browser - nobody chose it - is signed out at once,
// quietly, as THAT account (api.js signOutLeft: never another tab's stored profile, which stays). The cover says what
// is true (N2412). Refused or unanswered, it says the browser is still signed in to it, and the sign-out is tried again
// - 10 s, 1 minute, 5 minutes, then just past the idle end (the portal's leftSignedIn) - each only while the browser's
// session is still the one that answer set (another sign-in since: not this browser's any more, nothing is sent).
const AGAIN_MS = [10_000, 60_000, 300_000, 31 * 60_000];
function signOutLeftYes(email) {
  const proof = sessionProof();         // as that answer set it
  let tries = 0;
  async function attempt() {
    const gone = !proof || sessionProof() !== proof || await signOutLeft(email, proof);
    leftSays(gone ? LEFT_SET_UP_OUT : LEFT_SET_UP_IN);
    if (!gone && tries < AGAIN_MS.length) setTimeout(attempt, AGAIN_MS[tries++]);
  }
  attempt();
}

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
  const latestYes = useLatest();                  // "Finish setting up": answered for a screen still here (N2408)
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
    const current = latestYes();
    setErr("");
    setBusy(true);
    try {
      const { profile, recoveryCodes } = await confirmTwoStep(code);
      if (!current() || isLeft()) {             // N2408: never taken - nothing drawn, signed out as that account
        if (current()) over.current("");        // the key on screen is the account's now: it goes too
        signOutLeftYes(profile.email);
        return;
      }
      onSetUp(profile, recoveryCodes);
    } catch (ex) {
      if (!current() || isLeft()) return;       // a sign-in the page has left: a late refusal is not said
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
