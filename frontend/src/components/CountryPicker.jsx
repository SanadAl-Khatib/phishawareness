import React, { useId, useRef, useState } from "react";
import { NAMES } from "../countryNames.js";
import { countryName } from "../signIns.js";

// A searchable picker of countries (Phase 7b, N212): the countries listed so
// far as ticked boxes - the chosen ones, and those unticked here, which stay
// in place (a box that vanished would take the focus with it) - then, as a
// name or a code is typed, the other countries that match, at most SHOWN of
// them; one ticked there joins the list above and the focus goes back to the
// search. 1 to `max` (at the most, no more can be ticked). `chosen`: codes, in
// the order ticked; `onChange(codes)`; `legend`: what the countries are for.
// Enter in the search submits nothing (review FX40, N457): the search is a
// field of the form the picker serves, and the browser's Enter there would
// send that form - the setting saved, or "Allow until" given - before the
// country was even found.
const SHOWN = 12;
const BY_NAME = Object.keys(NAMES).sort((a, b) => NAMES[a].localeCompare(NAMES[b]));

export default function CountryPicker({ legend, chosen, onChange, max = 30 }) {
  const [listed, setListed] = useState(chosen);
  const [find, setFind] = useState("");
  const search = useRef(null);
  const id = useId();
  const typed = find.trim().toLowerCase();
  const matches = typed ? BY_NAME.filter((code) => !listed.includes(code)
    && (code.toLowerCase() === typed || NAMES[code].toLowerCase().includes(typed))).slice(0, SHOWN) : [];
  const full = chosen.length >= max;

  function tick(code, on) {
    onChange(on ? [...chosen, code] : chosen.filter((c) => c !== code));
    if (on && !listed.includes(code)) {
      setListed([...listed, code]);
      search.current?.focus();
    }
  }
  const box = (code) => {
    const on = chosen.includes(code);
    return (
      <li key={code}>
        <label className="check">
          <input type="checkbox" checked={on} disabled={!on && full} onChange={() => tick(code, !on)} />
          {" "}{countryName(code)}
        </label>
      </li>
    );
  };
  return (
    <fieldset className="field country-picker">
      <legend>{legend}</legend>
      {listed.length > 0 && <ul className="plain-list">{listed.map(box)}</ul>}
      <label htmlFor={`${id}-find`}>Find a country by name or code</label>
      <input id={`${id}-find`} ref={search} type="search" className="input" maxLength={60} value={find}
             onChange={(e) => setFind(e.target.value)}
             onKeyDown={(e) => { if (e.key === "Enter") e.preventDefault(); }}
             aria-describedby={`${id}-count`} />
      {typed && (matches.length
        ? <ul className="plain-list">{matches.map(box)}</ul>
        : <p className="field-hint">No other country matches that.</p>)}
      <div id={`${id}-count`} className="field-hint" aria-live="polite">{chosen.length} chosen - at most {max}.</div>
    </fieldset>
  );
}
