import React, { useEffect, useId, useRef, useState } from "react";
import { NOT_RESENT, UNREAD_CHANGE } from "../api.js";
import { focusIsStill, useTypedSecret } from "../hooks.js";
import { looksLikeAppCode, refusalText } from "../twoStep.js";

// A form that asks for one code of two-step sign-in before something is
// changed (Phase 6b): the "step-up" of a signed-in person's own changes
// (TwoStepPanel). `work(code)` makes the change - it throws an ApiError when
// refused: that is said here, and a wrong code is emptied for the next one -
// but a recovery code (typed where `any` kind is taken) stays to be corrected
// and is refused in its own words, as at the sign-in (review FX3).
// `any`: the field takes a recovery code as well as the app's code (letter
// keys, nothing offered by the browser). `said`: a refusal to open with.
// `children` come above the field (the new app's key). The focus starts in
// the field, which is described by the intro (what the change does) - or,
// when there are `children` to take in first, on the form's heading: in the
// field a screen reader would have passed them by (review FX5). After a
// refusal it goes to the field. `onCancel` is not heard while a code is
// being checked. What is typed is in the field alone, never in the page's
// HTML: a recovery code works once, but one typed and not sent stays good
// (Phase 9c, F-c; N3536).
export default function CodeForm({ title, intro, label, hint = "", any = false, submit, busyWith, work,
                                   onCancel, said = "", children }) {
  const code = useTypedSecret();
  const [typed, setTyped] = useState(false);     // whether there is one to send, and no more of it
  const [err, setErr] = useState(said);
  const [busy, setBusy] = useState(false);
  const heading = useRef(null);
  const id = useId();
  const opensOnHeading = useRef(!!children);
  useEffect(() => { if (opensOnHeading.current) heading.current?.focus(); else code.focus(); }, [code]);
  // a code the pause's question used up (api.js NOT_RESENT, N125): the field
  // gets the focus once that question's dialog has gone and given it back
  const [again, setAgain] = useState(0);
  useEffect(() => { if (again) code.focus(); }, [again, code]);

  async function onSubmit(e) {
    e.preventDefault();
    const sent = code.read();
    if (busy || !sent.trim()) return;
    const from = document.activeElement;
    setErr("");
    setBusy(true);
    try {
      await work(sent);             // done: the screen that asked moves on, and this form goes
    } catch (ex) {
      // (a 401 has already signed the console out, saying why - api.js)
      setBusy(false);
      const recovery = any && !looksLikeAppCode(sent);
      setErr(refusalText(ex, { recovery }));
      // an app code works once: the next try is a new one - so after a code sent
      // before this network's code (N125), whatever kind was typed
      // ... and a change made with an answer that could not be read (N1565): its code was used
      if (ex.code === NOT_RESENT || ex.code === UNREAD_CHANGE || (ex.code === "wrong_code" && !recovery)) {
        code.empty();
        setTyped(false);
      }
      if (ex.code === NOT_RESENT) setAgain((n) => n + 1);
      if (focusIsStill(from)) code.focus();
    }
  }

  const waiting = busy || undefined;
  return (
    <form className="code-form" aria-labelledby={`${id}-title`} onSubmit={onSubmit}>
      <h3 id={`${id}-title`} ref={heading} tabIndex={-1}>{title}</h3>
      <p id={`${id}-intro`}>{intro}</p>
      {children}
      <div className="field">
        <label htmlFor={`${id}-code`}>{label}</label>
        <input
          id={`${id}-code`}
          ref={code.ref}
          required
          className="input mono"
          maxLength={64}
          onChange={(e) => setTyped(!!e.target.value.trim())}
          {...(any
            ? { autoComplete: "off", autoCapitalize: "characters", spellCheck: false }
            : { autoComplete: "one-time-code", inputMode: "numeric" })}
          aria-describedby={hint ? `${id}-intro ${id}-hint ${id}-err` : `${id}-intro ${id}-err`}
        />
        {hint && <div id={`${id}-hint`} className="field-hint">{hint}</div>}
      </div>
      {/* a live region present from the start: a refusal that appears in it is announced */}
      <div role="alert" id={`${id}-err`} className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div className="form-actions">
        <button className="btn btn-primary" disabled={!typed} aria-disabled={waiting}>
          {busy ? busyWith : submit}
        </button>
        <button type="button" className="btn" onClick={() => { if (!busy) onCancel(); }} aria-disabled={waiting}>
          Cancel
        </button>
      </div>
    </form>
  );
}
