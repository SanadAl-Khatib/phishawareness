import React, { useId, useState } from "react";
import { people } from "../shared.jsx";
import Said from "./Said.jsx";
import { names } from "./run.js";

// The send (Phase 9c, R10-a; R3): with the person's own tick that the run is authorised, as a GoPhish launch asks -
// the tick's own value is sent, and the server refuses without it. Each person's email goes to the demo inbox on this
// PC alone.
export default function SendStep({ run, missing, busy, note, onSend }) {
  const id = useId();
  const [authorised, setAuthorised] = useState(false);
  return (
    <div className="panel">
      <div className="panel-head"><h2>Send it to the demo inbox</h2></div>
      <div className="panel-body">
        <p className="faint int-intro">
          Each person gets their own copy, with their own link, in the demo inbox on this PC. Nothing is sent by email.
          A run is sent once.
        </p>
        {missing.length > 0 && (
          <p className="banner banner-info flush">No approved draft yet for {names(missing)}: draft it above first.</p>
        )}
        <div className="field">
          <label className="check" htmlFor={`${id}-tick`}>
            <input id={`${id}-tick`} type="checkbox" checked={authorised}
                   onChange={(e) => setAuthorised(e.target.checked)} />
            {" "}I confirm this phishing simulation is authorised for these people.
          </label>
        </div>
        <Said note={note} at="send" />
        <div className="form-actions">
          <button type="button" className="btn btn-primary" disabled={!authorised}
                  aria-disabled={busy ? true : undefined} onClick={() => onSend(authorised)}>
            {busy === "send" ? "Sending..." : `Send to ${people(run.people.length)}`}
          </button>
        </div>
      </div>
    </div>
  );
}
