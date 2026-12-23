import React, { useId, useState } from "react";
import { focusIsStill } from "../hooks.js";
import { refusalText } from "../twoStep.js";
import Dialog from "./Dialog.jsx";
import OwnCode, { useOwnCode } from "./OwnCode.jsx";

// A dialog that asks for the administrator's own code before a change is made: someone's two-step sign-in reset
// (ResetTwoStep), a secret's Rotate or Generate (Integration), a higher role (ManageUsers). `title`;
// `children`: what the change does - the dialog is described by it; `submit` / `busyWith`: its button's words;
// `danger`: its look. `work(code)` makes the change, and the screen that asked then closes the dialog; refused, it
// throws, and that is said here - a wrong code is never an ended session. `onCancel` is not heard while the code is
// being checked.
export default function CodeDialog({ title, submit, busyWith, danger = false, work, onCancel, children }) {
  const id = useId();
  const own = useOwnCode();
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(e) {
    e.preventDefault();
    if (busy || !own.typed) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    own.sending();
    try {
      await work(own.read());
    } catch (ex) {
      // (a 401 has already signed the console out, saying why - api.js)
      setBusy(false);
      setErr(refusalText(ex));
      own.refused(ex, from);
      if (focusIsStill(from)) own.focus();          // the dialog's one field: every refusal's next step
    }
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title={title} describedBy={`${id}-text`} onCancel={cancel}>
      <p id={`${id}-text`}>{children}</p>
      <form onSubmit={send}>
        <OwnCode id={`${id}-code`} own={own} errId={`${id}-err`} className="field" />
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" id={`${id}-err`} className={err ? "banner banner-error flush" : undefined}>{err}</div>
        <div className="form-actions">
          <button className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={!own.typed}
                  aria-disabled={busy || undefined}>
            {busy ? busyWith : submit}
          </button>
          <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
