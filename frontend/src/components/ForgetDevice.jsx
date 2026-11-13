import React, { useRef, useState } from "react";
import { forgetDevice } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import Dialog from "./Dialog.jsx";

// Forget asks first (the user's Gate 2 answer C3 - N101 amended): which device,
// what happens - the device row goes, nothing else (backend routes_security.py
// forget_device): a sign-in running on it goes on - and that it cannot be
// undone. Cancel comes first, so the focus starts on it. Built as WasntMe is.
// Done: `onDone()` - the panel closes it and reads the lists again. Gone
// already (404): `onGone(sentence)` - the panel closes it, says so and reads
// the lists again. Any other refusal (busy, no answer) is said here, the focus
// on it, and Yes can be pressed again. (A 401 has signed the console out.)
// `title` / `detail`: the row's own words.
const FORGET_POINTS = [
  "The next sign-in from this browser counts as a new device, and you get an email about it (at most one a day "
    + "for the same browser).",
  "A sign-in running on it now is not ended.",
];
const UNDONE = "This cannot be undone.";

export default function ForgetDevice({ id, title, detail, onCancel, onDone, onGone }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);
  const latest = useLatest();

  async function forget() {
    if (busy) return;
    // an answer for a console that has moved on (signed out: this dialog is gone) does nothing
    const current = latest();
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await forgetDevice(id);
    } catch (ex) {
      if (!current()) return;
      setBusy(false);
      if (ex.status === 404) {
        onGone(ex.message);
        return;
      }
      setErr(ex.message);
      if (focusIsStill(from)) problem.current?.focus();
      return;
    }
    if (current()) onDone();
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title="Forget this device?" describedBy="forget-device-text" onCancel={cancel}>
      <div id="forget-device-text">
        <p><strong>{title}</strong>{" "}<span className="dim">{detail}</span></p>
        <ul className="steps">
          {FORGET_POINTS.map((point) => <li key={point}>{point}</li>)}
        </ul>
        <p>{UNDONE}</p>
      </div>
      {/* a live region present from the start: a refusal that appears in it is announced */}
      <div role="alert" ref={problem} tabIndex={-1} className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        <button type="button" className="btn btn-danger" onClick={forget} aria-disabled={busy || undefined}>
          {busy ? "Forgetting..." : "Yes, forget it"}
        </button>
      </div>
    </Dialog>
  );
}
