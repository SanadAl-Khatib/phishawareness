import React, { useRef, useState } from "react";
import { removeAllowance } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import Dialog from "./Dialog.jsx";

// Remove asks first (Phase 7b, N191, N214 - as Forget does, 7a's G2-C): whose
// allowance, what it allows, and what removing does. Cancel comes first, so
// the focus starts on it. Done: `onDone()`; not active any more (404 - run
// out, or removed by another administrator): `onGone(sentence)`; any other
// refusal is said here, the focus on it. (A 401 has signed the console out.)
const POINTS = [
  "From the next sign-in or request it lets nothing through: from outside the trusted countries, Block stops "
    + "them again.",
  "They are told by email.",
];

export default function RemoveAllowance({ allowance, account, said, onCancel, onDone, onGone }) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);
  const latest = useLatest();

  async function remove() {
    if (busy) return;
    const current = latest();
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await removeAllowance(allowance.id);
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
    <Dialog title="Remove this allowance?" describedBy="remove-allowance-text" onCancel={cancel}>
      <div id="remove-allowance-text">
        <p><strong>{account}</strong>{" "}<span className="dim">{said}</span></p>
        <ul className="steps">
          {POINTS.map((point) => <li key={point}>{point}</li>)}
        </ul>
      </div>
      {/* a live region present from the start: a refusal that appears in it is announced */}
      <div role="alert" ref={problem} tabIndex={-1} className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div className="form-actions">
        <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        <button type="button" className="btn btn-danger" onClick={remove} aria-disabled={busy || undefined}>
          {busy ? "Removing..." : "Yes, remove it"}
        </button>
      </div>
    </Dialog>
  );
}
