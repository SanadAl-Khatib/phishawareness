import React, { useRef, useState } from "react";
import { confirmNetwork } from "../api.js";
import { focusIsStill, useSaid } from "../hooks.js";
import { isCompleteCode, refusalText } from "../twoStep.js";
import Dialog from "./Dialog.jsx";

// The code to go on (Phase 7a, N19): this sign-in is being used from a
// network it has not used, and the server holds its requests (api.js
// paused()) until the owner's code for that network comes. Right: what was
// held goes on and this dialog closes (`onConfirmed`). A wrong code or a lock
// is said in the server's words; the 5th wrong code from the network ends the
// sign-in (api.js signs the console out, saying why). Only a complete code is
// sent (the user's Gate 2 answer A1; N644): the server counts a code it cannot
// read as a wrong one, so anything else typed is not sent - the entry stays,
// the field is marked and has the focus, and its line says INCOMPLETE (said
// again at each such send: its region is emptied first - useSaid); the mark
// and the line go at the next send. There is nothing to
// cancel to - every request waits for the code - so Escape does nothing here;
// `onSignOut` is the other way out (and a recovery code works at the next
// sign-in). `sentence`: the server's. `typed`: what was typed for this
// question before its dialog was drawn again (an account link's page took the
// tab, then its Cancel) - given back, the caret after it; `onTyped` hears each
// change of the field, so App keeps it for the question (api.js keepTyped).
export const INCOMPLETE = "Type the 6 digits your authenticator app shows now.";

export default function ConfirmNetwork({ sentence, typed = "", onTyped = () => {}, onConfirmed, onSignOut }) {
  const [code, setCodeHere] = useState(typed);
  const setCode = (value) => {
    setCodeHere(value);
    onTyped(value);
  };
  const [err, setErr] = useState("");
  const [incomplete, setIncomplete] = useState(false);   // the last send was no complete code: the field is marked
  const [line, sayLine] = useSaid();
  const [busy, setBusy] = useState(false);
  const field = useRef(null);

  async function submit(e) {
    e.preventDefault();
    if (busy || !code.trim()) return;
    const from = document.activeElement;
    setErr("");
    setIncomplete(false);
    if (!isCompleteCode(code)) {           // nothing is sent: no try is counted
      setIncomplete(true);
      sayLine(INCOMPLETE);
      field.current?.focus();
      return;
    }
    sayLine("");
    setBusy(true);
    try {
      await confirmNetwork(code);
    } catch (ex) {
      // (a 401 has signed the console out, saying why - api.js: this dialog goes with it)
      setBusy(false);
      setErr(refusalText(ex));
      if (ex.code === "wrong_code") setCode("");       // each code works once: the next try is a new one
      if (focusIsStill(from)) field.current?.focus();
      return;
    }
    setBusy(false);         // never left busy, should this dialog stay a moment longer (FX16)
    onConfirmed();
  }

  function signOut() {
    if (!busy) onSignOut();
  }

  return (
    // shown above the cover of a page given back from the browser's cache: it holds nothing of the account and is the
    // only way to the server's answer that takes the cover away (Phase 8, G1 R5 - away.js, styles.css)
    <Dialog title="Type your code to go on" describedBy="confirm-network-text" onCancel={() => {}}
            className="over-cover">
      <p id="confirm-network-text">{sentence}</p>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor="confirm-network-code">Code from your authenticator app</label>
          <input
            id="confirm-network-code"
            ref={field}
            required
            className="input mono"
            maxLength={64}
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            aria-invalid={incomplete || undefined}
            aria-describedby="confirm-network-hint confirm-network-err"
          />
          <div id="confirm-network-hint" className="field-hint">
            After 5 wrong codes from this network, this sign-in ends. No phone at hand? Sign out, then sign in
            again with a recovery code.
          </div>
        </div>
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" id="confirm-network-err" className={err || line ? "banner banner-error flush" : undefined}>
          {err || line}
        </div>
        <div className="form-actions">
          <button className="btn btn-primary" disabled={!code.trim()} aria-disabled={busy || undefined}>
            {busy ? "Checking..." : "Go on"}
          </button>
          <button type="button" className="btn" onClick={signOut} aria-disabled={busy || undefined}>Sign out</button>
        </div>
      </form>
    </Dialog>
  );
}
