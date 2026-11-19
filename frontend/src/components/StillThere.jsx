import React, { useEffect, useRef, useState } from "react";
import { OUTSIDE_COUNTRY } from "../api.js";
import { focusBack } from "../hooks.js";
import { IDLE_MS } from "../sessionWatch.js";
import { localTime } from "../time.js";

// "Still there?" (Phase 6a-1, WCAG 2.2.1 Timing Adjustable): shown two
// minutes before an idle console is signed out. A modal alert dialog - the
// focus starts on "Stay signed in" and stays inside, Escape means stay, and
// the focus goes back where it was. The time left is announced politely and
// only as its wording changes (about once a minute), never every second.
// `idleUntil`: the idle end (ISO); `deadline`: the same on this browser's
// clock (ms); `onStay`: the keepalive (throws an ApiError).
const TICK_MS = 5_000;

function timeLeft(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s > 90) return `About ${Math.round(s / 60)} minutes left.`;
  if (s > 30) return "About 1 minute left.";
  return "Less than a minute left.";
}

export default function StillThere({ idleUntil, deadline, signedInUntil, endsAt, onStay, onSignOut }) {
  const [now, setNow] = useState(Date.now);
  // where the focus was - read while this first renders, BEFORE the commit
  // makes the page behind inert (an effect runs after it: the browser has
  // already moved the focus off, and StrictMode's second run would read this
  // dialog's own button - review FX6)
  const [before] = useState(() => document.activeElement);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const box = useRef(null);
  const stayButton = useRef(null);
  const alive = useRef(true);

  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), TICK_MS);
    return () => clearInterval(tick);
  }, []);
  useEffect(() => {
    alive.current = true;
    stayButton.current?.focus();
    return () => {
      alive.current = false;
      focusBack(before);            // gone from the page meanwhile: to the view (FX22)
    };
  }, [before]);

  async function stay() {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      await onStay();
    } catch (e) {
      // a 401 has already signed the console out, saying why (api.js) - all but Block's refusal of this
      // network (Phase 7b): no end, and nothing was kept - said here, in the dialog
      if (alive.current && (e?.status !== 401 || e.code === OUTSIDE_COUNTRY)) setErr(e.message);
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function onKeyDown(e) {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();          // it is this dialog's answer - nothing behind it closes (FX5)
      stay();
      return;
    }
    if (e.key !== "Tab") return;
    const buttons = box.current.querySelectorAll("button");
    const first = buttons[0];
    const last = buttons[buttons.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  return (
    <div className="modal-scrim">
      <div className="modal panel" role="alertdialog" aria-modal="true" ref={box} onKeyDown={onKeyDown}
           aria-labelledby="still-there-title" aria-describedby="still-there-text">
        <div className="panel-body">
          <h2 id="still-there-title">Still there?</h2>
          <p id="still-there-text">
            You have not used the console for a while. For your security it will sign you out
            at {localTime(idleUntil)}.
            {/* staying cannot give a full idle period: say so (FX13, WCAG 2.2.1) */}
            {endsAt - now < IDLE_MS && (
              ` Your sign-in ends at ${localTime(signedInUntil)} in any case - staying keeps you until then.`
            )}
          </p>
          <p className="faint" aria-live="polite">{timeLeft(deadline - now)}</p>
          <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
          <div className="form-actions">
            <button ref={stayButton} className="btn btn-primary" onClick={stay} aria-disabled={busy || undefined}>
              {busy ? "Staying..." : "Stay signed in"}
            </button>
            <button className="btn" onClick={onSignOut}>Sign out</button>
          </div>
        </div>
      </div>
    </div>
  );
}
