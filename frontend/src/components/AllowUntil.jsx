import React, { useRef, useState } from "react";
import { NOT_RESENT, allowUntil } from "../api.js";
import { focusIsStill } from "../hooks.js";
import { countryNames } from "../signIns.js";
import { refusalText } from "../twoStep.js";
import CountryPicker from "./CountryPicker.jsx";
import Dialog from "./Dialog.jsx";

// "Allow until" (Phase 7b, N191, N212-N214) on a sign-in Block stopped: the
// person may sign in from outside the trusted countries until the end of a
// date - from the countries that were outside then ("these", preselected: one
// step), chosen ones (1 to 30, the stopped ones ticked already), or all
// countries - which is Block switched off for them, so it needs YOUR code. The
// date: 7 days on unless changed, at most 30 - by the organisation's own days
// (the server checks; the field goes by the viewer's). The entry is marked
// reviewed with it (a review given stays), with the note. `entry`: the list's
// row; `summary`: the entry in words; `onDone()`; `onGone(sentence)` - not
// there any more (404); `onCancel()`. Any other refusal is said here, the
// focus on it: your own entry (403), a wrong code (the field emptied for the
// next one), a lock on your codes (429, with when they are checked again),
// the date (422). (A 401 has signed the console out.)
export const TITLE = "Allow sign-ins from outside the trusted countries?";
const DAYS = 7;
const MOST_DAYS = 30;
const UNKNOWN = "unknown";             // an unknown country cannot be chosen (N212): "these" covers it
const CHOOSE_ONE = "Choose at least one country.";

// the date `n` days from today, as a date field holds it (the viewer's own days)
function day(n) {
  const d = new Date();
  d.setDate(d.getDate() + n);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export default function AllowUntil({ entry, summary, onDone, onGone, onCancel }) {
  const outside = entry.country?.outside || [];
  const [scope, setScope] = useState("these");
  const [chosen, setChosen] = useState(() => outside.map((p) => p.code).filter((code) => code !== UNKNOWN));
  const [until, setUntil] = useState(() => day(DAYS));
  const [note, setNote] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const problem = useRef(null);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const from = document.activeElement;
    setErr("");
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
      setErr(refusalText(ex));
      if (ex.code === "wrong_code" || ex.code === NOT_RESENT) setCode("");      // each code works once
      if (focusIsStill(from)) problem.current?.focus();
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
            <input id="allow-until-code" className="input mono" maxLength={64} inputMode="numeric"
                   autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)}
                   aria-describedby="allow-until-code-hint" />
            <div id="allow-until-code-hint" className="field-hint">
              All countries switches Block off for this person until then, so it needs your own code.
            </div>
          </div>
        )}
        <div className="field">
          <label htmlFor="allow-until-date">Until the end of</label>
          <input id="allow-until-date" type="date" className="input" value={until} min={day(0)}
                 max={day(MOST_DAYS)} onChange={(e) => setUntil(e.target.value)}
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
        <div role="alert" ref={problem} tabIndex={-1} className={err ? "banner banner-error flush" : undefined}>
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
