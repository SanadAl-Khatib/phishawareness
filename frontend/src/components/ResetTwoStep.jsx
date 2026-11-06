import React, { useEffect, useRef, useState } from "react";
import { NOT_RESENT, resetTwoStep } from "../api.js";
import { focusIsStill } from "../hooks.js";
import { refusalText } from "../twoStep.js";
import Dialog from "./Dialog.jsx";

// An administrator resets someone's lost two-step sign-in (Phase 6b; Phase 6
// Gate 1 Q6): the person's authenticator and recovery codes go, their
// sign-ins end, and they set it up again at their next sign-in. The server
// wants a code of the ADMINISTRATOR's own authenticator with it (a step-up:
// a session alone - left open, or stolen - resets nobody). A wrong code is
// said here; it is never an ended session. `user`: the account's row ({id,
// email}); `onDone()`: it was reset; `onCancel()`.
export default function ResetTwoStep({ tenantId, user, onDone, onCancel }) {
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const field = useRef(null);
  // a code the pause's question used up (api.js NOT_RESENT, N125): the field
  // gets the focus once that question's dialog has gone and given it back
  const [again, setAgain] = useState(0);
  useEffect(() => { if (again) field.current?.focus(); }, [again]);

  async function submit(e) {
    e.preventDefault();
    if (busy || !code.trim()) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await resetTwoStep(tenantId, user.id, code);
    } catch (ex) {
      // (a 401 has already signed the console out, saying why - api.js)
      setBusy(false);
      setErr(refusalText(ex));
      // each code works once: the next try is a new one - after a code sent
      // before this network's code too (N125)
      if (ex.code === "wrong_code" || ex.code === NOT_RESENT) setCode("");
      if (ex.code === NOT_RESENT) setAgain((n) => n + 1);
      if (focusIsStill(from)) field.current?.focus();
      return;
    }
    onDone();
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title={`Reset two-step sign-in for ${user.email}?`} describedBy="reset-two-step-text" onCancel={cancel}>
      <p id="reset-two-step-text">
        <strong>{user.email}</strong> can no longer use their authenticator app or recovery codes, and is
        signed out everywhere. At their next sign-in they set two-step sign-in up again. They are told by
        email that you did this.
      </p>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="reset-two-step-code">Code from your own authenticator app</label>
          <input
            id="reset-two-step-code"
            ref={field}
            required
            className="input mono"
            maxLength={64}
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            aria-describedby="reset-two-step-hint reset-two-step-err"
          />
          <div id="reset-two-step-hint" className="field-hint">
            It proves that it is you doing this. A recovery code does not work here.
          </div>
        </div>
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" id="reset-two-step-err" className={err ? "banner banner-error flush" : undefined}>{err}</div>
        <div className="form-actions">
          <button className="btn btn-danger" disabled={!code.trim()} aria-disabled={busy || undefined}>
            {busy ? "Resetting..." : "Reset two-step sign-in"}
          </button>
          <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
