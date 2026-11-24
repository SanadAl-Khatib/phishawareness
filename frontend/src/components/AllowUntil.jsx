import React, { useEffect, useRef, useState } from "react";
import { NOT_RESENT, allowUntil } from "../api.js";
import { focusIsStill } from "../hooks.js";
import { daysOn, orgDay } from "../orgDays.js";
import { countryNames } from "../signIns.js";
import { refusalText } from "../twoStep.js";
import CountryPicker from "./CountryPicker.jsx";
import Dialog from "./Dialog.jsx";

// "Allow until" (Phase 7b, N191, N212-N214) on a sign-in Block stopped: the
// person may sign in from outside the trusted countries until the end of a
// date - from the countries that were outside then ("these", preselected: one
// step), chosen ones (1 to 30, the stopped ones ticked already), or all
// countries - which is Block switched off for them, so it needs YOUR code. The
// date: 7 days on unless changed, at most 30 - by the organisation's own days,
// its time zone the entry's (review FX66, N507; the server checks too). The entry is marked
// reviewed with it (a review given stays), with the note. `entry`: the list's
// row; `summary`: the entry in words; `onDone()`; `onGone(sentence)` - not
// there any more (404); `onUnread(sentence)` - a yes this page could not read
// (api.js ALLOW_UNREAD): the allowance may have been given, so the dialog goes
// and the page says it - not here, where one more press could give a second
// (review FX99, the front re-review's Q3 - N624); `onCancel()`. Any other
// refusal is said here, the focus on it: your own entry (403), a lock on
// your codes (429, with when they are checked again), the date (422). A
// refused code is the code field's (review FX43, N460 - the apps' code-form
// rule, 6c FX13): each code works once, so the field is emptied and has the
// focus for the next one - marked
// invalid (and described by the refusal) after a wrong code; unmarked after
// a code the code to go on used up (NOT_RESENT, N125), once that question's
// dialog has gone. The mark goes when the form is sent again. (A 401 has
// signed the console out.)
export const TITLE = "Allow sign-ins from outside the trusted countries?";
const DAYS = 7;
const MOST_DAYS = 30;
const UNKNOWN = "unknown";             // an unknown country cannot be chosen (N212): "these" covers it
const CHOOSE_ONE = "Choose at least one country.";

export default function AllowUntil({ entry, summary, onDone, onGone, onUnread, onCancel }) {
  const outside = entry.country?.outside || [];
  const [scope, setScope] = useState("these");
  const [chosen, setChosen] = useState(() => outside.map((p) => p.code).filter((code) => code !== UNKNOWN));
  // the organisation's today, when the dialog opens (FX66): the viewer's days count for nothing
  const [today] = useState(() => orgDay(Date.now(), entry.time_zone));
  const [until, setUntil] = useState(() => daysOn(today, DAYS));
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [codeWrong, setCodeWrong] = useState(false);       // the last code sent was wrong: the field is marked
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);
  const field = useRef(null);
  // a code the code to go on used up: the field gets the focus once that
  // question's dialog has gone and given it back (as ResetTwoStep)
  const [again, setAgain] = useState(0);
  useEffect(() => { if (again) field.current?.focus(); }, [again]);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const from = document.activeElement;
    setErr("");
    setCodeWrong(false);
    if (scope === "chosen" && !chosen.length) {
      setErr(CHOOSE_ONE);
      problem.current?.focus();
      return;
    }
    setBusy(true);
    try {
      await allowUntil(entry.id, { scope, countries: chosen, until, note: note.trim(), code });
    } catch (ex) {
      setBusy(false);
      if (ex.status === 404) {
        onGone(ex.message);
        return;
      }
      if (ex.status >= 200 && ex.status < 300) {         // a yes that could not be read (FX99, N624)
        onUnread(ex.message);
        return;
      }
      setErr(refusalText(ex));
      const spent = ex.code === "wrong_code" || ex.code === NOT_RESENT;        // each code works once
      if (spent) setCode("");
      if (ex.code === "wrong_code") setCodeWrong(true);
      if (ex.code === NOT_RESENT) setAgain((n) => n + 1);
      if (focusIsStill(from)) (spent && field.current ? field : problem).current?.focus();
      return;
    }
    onDone();
  }

  function cancel() {
    if (!busy) onCancel();
  }

  const these = countryNames(outside.map((p) => p.name)) || "the countries it came from";
  const choice = (value, label) => (
    <label className="check">
      <input type="radio" name="allow-until-scope" value={value} checked={scope === value}
             onChange={() => setScope(value)} />
      {" "}{label}
    </label>
  );
  return (
    <Dialog title={TITLE} describedBy="allow-until-text" onCancel={cancel}>
      <p id="allow-until-text">{summary}</p>
      <form onSubmit={submit}>
        <fieldset className="field">
          <legend>Allow sign-ins from</legend>
          {choice("these", `These countries only: ${these}`)}
          {choice("chosen", "Chosen countries")}
          {choice("any", "All countries")}
        </fieldset>
        {scope === "chosen" && (
          <CountryPicker legend="The countries to allow (1 to 30)" chosen={chosen} onChange={setChosen} />
        )}
        {scope === "any" && (
          <div className="field">
            <label htmlFor="allow-until-code">Your code from your authenticator app</label>
            <input id="allow-until-code" ref={field} className="input mono" maxLength={64} inputMode="numeric"
                   autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                   aria-invalid={codeWrong || undefined}
                   aria-describedby={codeWrong ? "allow-until-code-hint allow-until-err" : "allow-until-code-hint"} />
            <div id="allow-until-code-hint" className="field-hint">
              All countries switches Block off for this person until then, so it needs your own code.
            </div>
          </div>
        )}
        <div className="field">
          <label htmlFor="allow-until-date">Until the end of</label>
          <input id="allow-until-date" type="date" className="input" value={until} min={today}
                 max={daysOn(today, MOST_DAYS)} onChange={(e) => setUntil(e.target.value)}
                 aria-describedby="allow-until-date-hint" />
          <div id="allow-until-date-hint" className="field-hint">
            At most 30 days from today, by your organisation&apos;s own days.
          </div>
        </div>
        <div className="field">
          <label htmlFor="allow-until-note">Note (optional)</label>
          <textarea id="allow-until-note" className="input" rows={2} maxLength={500} value={note}
                    onChange={(e) => setNote(e.target.value)} aria-describedby="allow-until-note-hint" />
          <div id="allow-until-note-hint" className="field-hint">
            What you found - it goes with the entry, marked reviewed. The other administrators see it.
          </div>
        </div>
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" id="allow-until-err" ref={problem} tabIndex={-1}
             className={err ? "banner banner-error flush" : undefined}>
          {err}
        </div>
        <div className="form-actions">
          <button className="btn btn-primary" disabled={scope === "any" && !code.trim()}
                  aria-disabled={busy || undefined}>
            {busy ? "Allowing..." : "Allow"}
          </button>
          <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
