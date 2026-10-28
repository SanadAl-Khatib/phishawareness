import React, { useRef, useState } from "react";
import { markReviewed } from "../api.js";
import { focusIsStill } from "../hooks.js";
import Dialog from "./Dialog.jsx";

// An administrator marks an entry of the "To review" list reviewed (Phase 7a,
// N20): it leaves the list for the Reviewed one, with who and when - and a
// note on what they found, if they write one (the other administrators see
// it). `entry`: the list's row; `summary`: the entry in words; `onDone()`: it
// is reviewed; `onGone(sentence)`: it was not there any more (reviewed by
// someone else meanwhile - the server's 404); `onCancel()`. Any other refusal
// is said here, the focus goes to it and the note stays.
export default function MarkReviewed({ entry, summary, onDone, onGone, onCancel }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await markReviewed(entry.id, note.trim());
    } catch (ex) {
      // (a 401 has already signed the console out, saying why - api.js)
      setBusy(false);
      if (ex.status === 404) {
        onGone(ex.message);
        return;
      }
      setErr(ex.message);
      if (focusIsStill(from)) problem.current?.focus();
      return;
    }
    onDone();
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title="Mark as reviewed?" describedBy="mark-reviewed-text" onCancel={cancel}>
      <p id="mark-reviewed-text">{summary}</p>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="mark-reviewed-note">Note (optional)</label>
          <textarea id="mark-reviewed-note" className="input" rows={3} maxLength={500} value={note}
                    onChange={(e) => setNote(e.target.value)} aria-describedby="mark-reviewed-hint" />
          <div id="mark-reviewed-hint" className="field-hint">
            What you found - for example, that you asked them and it was them. Up to 500 characters; the other
            administrators see it.
          </div>
        </div>
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" ref={problem} tabIndex={-1} className={err ? "banner banner-error flush" : undefined}>
          {err}
        </div>
        <div className="form-actions">
          <button className="btn btn-primary" aria-disabled={busy || undefined}>
            {busy ? "Marking..." : "Mark reviewed"}
          </button>
          <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
