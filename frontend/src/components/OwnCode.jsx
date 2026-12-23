import React, { useCallback, useEffect, useState } from "react";
import { NOT_RESENT } from "../api.js";
import { focusIsStill, useTypedSecret } from "../hooks.js";

// The code of the administrator's OWN authenticator that a change asks for (a step-up): someone's two-step sign-in
// reset (Phase 6b) and, since the gate of 23 December 2026, an invitation, a new organisation, a service token, a new
// secret and a higher role - a session alone, left open or stolen, makes none of them. `useOwnCode()` holds the field
// for the form it is in; <OwnCode> draws it, the form's last one (CodeDialog: a dialog that asks for nothing else).
// What is typed is in the field alone (useTypedSecret): a recovery code typed there by mistake is refused and stays good.
// * `typed`: is there a code to send?  `read()`: the code.  `drop()`: the form is closed, or its change was made.
// * `sending()`: a new try - the last one's mark goes.
// * `refused(ex, from)`: what a refusal leaves of the code. The server asks for it last, so after any other refusal (an
//   address that is taken) it is still good and stays. It is used up, or may be, after a wrong code, after the code to
//   go on (api.js NOT_RESENT, N125 - the focus comes once that question's dialog has given it back), after a yes that
//   could not be read or no answer at all, and after a server error that is not "busy": an invitation's email is sent
//   last, once the code was taken. No code outlives a lock (N3949). Then the field is emptied for the next one and has the focus - unless the person moved it (`from`).
const used = (ex) => ["wrong_code", "locked", NOT_RESENT].includes(ex.code) || ex.status === 0
  || (ex.status >= 200 && ex.status < 300) || (ex.status >= 500 && !ex.busy);

export function useOwnCode() {
  const field = useTypedSecret();
  const [typed, setTyped] = useState(false);
  const [wrong, setWrong] = useState(false);
  const [again, setAgain] = useState(0);
  useEffect(() => { if (again) field.focus(); }, [again, field]);

  const drop = useCallback(() => {
    field.empty();
    setTyped(false);
    setWrong(false);
  }, [field]);

  function refused(ex, from) {
    if (!used(ex)) return;
    drop();
    setWrong(ex.code === "wrong_code");
    if (ex.code === NOT_RESENT) setAgain((n) => n + 1);
    if (focusIsStill(from)) field.focus();
  }

  return { ref: field.ref, read: field.read, focus: field.focus, typed, setTyped, wrong,
           sending: () => setWrong(false), drop, refused };
}

// `id`: the field's; `errId`: the line that says the refusals - the field is described by it, as by its hint.
// `missing`: what is said at the field of a form sent without a code (the service token's). `className`: the frame of a
// field in the form around it.
export default function OwnCode({ id, own, errId, missing = "", className = "form-field", onChange }) {
  return (
    <div className={className}>
      <label htmlFor={id}>Code from your own authenticator app</label>
      <input
        id={id}
        ref={own.ref}
        required
        className="input mono"
        maxLength={64}
        inputMode="numeric"
        autoComplete="one-time-code"
        aria-invalid={own.wrong || missing ? true : undefined}
        aria-describedby={`${id}-hint ${missing ? `${id}-missing` : errId}`}
        onChange={(e) => {
          own.setTyped(!!e.target.value.trim());
          onChange?.();
        }}
      />
      <div id={`${id}-hint`} className="field-hint">
        It proves that it is you doing this. Each code works once: after your sign-in or another change, wait for the
        next one. A recovery code does not work here.
      </div>
      {missing && <span id={`${id}-missing`} className="field-err">{missing}</span>}
    </div>
  );
}
