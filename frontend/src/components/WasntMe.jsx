import React, { useRef, useState } from "react";
import { wasntMe } from "../api.js";
import { focusIsStill } from "../hooks.js";
import Dialog from "./Dialog.jsx";

// "This wasn't me" (Phase 7a, N9, Gate 1 Q3): a sign-in to the account was
// not its owner, and every way in is taken away at once. The dialog says what
// happens before anything does; it asks for no code of its own (N11 - it only
// takes access away; on a network the sign-in has not used the code question
// comes above this dialog first, as for every request - Gate 2 A2). Yes: the console signs out, saying what happened (api.js
// wasntMe). A refusal is said here and the focus goes to it. Cancel comes
// first, so the focus starts on it - not on the button that cannot be undone.
// `role`: the person's - the super administrator has no administrators to
// tell, and their lost authenticator app is reset on the server.
const POINTS = [
  "Every sign-in to your account ends - this one too.",
  "Your password stops working. A link to choose a new one goes to your email address - it works for 1 hour.",
  "Your unused recovery codes are cancelled.",
  "Every device is forgotten.",
];
const TOLD = "Your administrators are told.";
const APP_STAYS = "Your authenticator app keeps working. Without it, an administrator must reset your two-step "
  + "sign-in before you can sign in again.";
const APP_STAYS_SUPER = "Your authenticator app keeps working. Without it, two-step sign-in must be reset on the "
  + "server before you can sign in again.";

export default function WasntMe({ role, onCancel }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);
  const superAdmin = role === "super_admin";

  async function report() {
    if (busy) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await wasntMe();
    } catch (ex) {
      // (a 401 has already signed the console out, saying why - api.js)
      setBusy(false);
      setErr(ex.message);
      if (focusIsStill(from)) problem.current?.focus();
    }
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title="Report a sign-in that wasn't you?" describedBy="wasnt-me-text" onCancel={cancel}>
      <div id="wasnt-me-text">
        <p>This takes every way into your account away at once:</p>
        <ul className="steps">
          {POINTS.map((point) => <li key={point}>{point}</li>)}
          {!superAdmin && <li>{TOLD}</li>}
        </ul>
        <p>{superAdmin ? APP_STAYS_SUPER : APP_STAYS}</p>
      </div>
      {/* a live region present from the start: a refusal that appears in it is announced */}
      <div role="alert" ref={problem} tabIndex={-1} className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        <button type="button" className="btn btn-danger" onClick={report} aria-disabled={busy || undefined}>
          {busy ? "Reporting..." : "Yes, it wasn't me"}
        </button>
      </div>
    </Dialog>
  );
}
