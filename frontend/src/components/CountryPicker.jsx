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
// country was even found. The Enter that ends an input method's composition
// is the IME's own and submits nothing: it is left alone (review FX69, as the
// portal page's - N592).
// What the search found, and a match ticked, are said in a polite live region
// present from the start (review FX38, N455): how many other countries match,
// "No other country matches that.", that more of the name finds the others
// when more match than are shown - and which country a ticked match added (the
// focus leaves its box for the search, so the box's own new state is not
// heard). Set when the search changes, not at each render: a line that stays
// the same is not said again at the next key. A tick or an untick made in the
// list itself empties the "added" line - it is no longer the last thing done,
// and the count line says the new count; what the search found stays (review
// FX93, RF2-4 - N628).
const SHOWN = 12;
const BY_NAME = Object.keys(NAMES).sort((a, b) => NAMES[a].localeCompare(NAMES[b]));
const typedOf = (text) => text.trim().toLowerCase();
// every other country a search finds - by its code, or by a part of its name
const found = (typed, listed) => (typed ? BY_NAME.filter((code) => !listed.includes(code)
  && (code.toLowerCase() === typed || NAMES[code].toLowerCase().includes(typed))) : []);
function foundLine(typed, listed) {
  if (!typed) return "";
  const n = found(typed, listed).length;
  if (!n) return "No other country matches that.";
  if (n > SHOWN) return `${SHOWN} shown - type more of the name to see the others.`;
  return n === 1 ? "1 country matches." : `${n} countries match.`;
}

export default function CountryPicker({ legend, chosen, onChange, max = 30 }) {
  const [listed, setListed] = useState(chosen);
  const [find, setFind] = useState("");
  const [said, setSaid] = useState("");           // what the search found, or the match just ticked (FX38)
  const [added, setAdded] = useState(false);      // ... last set by a match ticked: "<Country> added." (FX93)
  const search = useRef(null);
  const id = useId();
  const matches = found(typedOf(find), listed).slice(0, SHOWN);
  const full = chosen.length >= max;

  function look(text) {
    setFind(text);
    setSaid(foundLine(typedOf(text), listed));
    setAdded(false);
  }
  function tick(code, on) {
    onChange(on ? [...chosen, code] : chosen.filter((c) => c !== code));
    if (on && !listed.includes(code)) {
      setListed([...listed, code]);
      setSaid(`${countryName(code)} added.`);
      setAdded(true);
      search.current?.focus();
    } else if (added) {
      setSaid("");                // a box in the list itself (FX93)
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
      {/* role said outright: WebKit drops it from a list without bullets (review FX42, N459) */}
      {listed.length > 0 && <ul className="plain-list" role="list">{listed.map(box)}</ul>}
      <label htmlFor={`${id}-find`}>Find a country by name or code</label>
      <input id={`${id}-find`} ref={search} type="search" className="input" maxLength={60} value={find}
             onChange={(e) => look(e.target.value)}
             onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) e.preventDefault(); }}
             aria-describedby={`${id}-count`} />
      <div className="field-hint" aria-live="polite" aria-atomic="true">{said}</div>
      {matches.length > 0 && <ul className="plain-list" role="list">{matches.map(box)}</ul>}
      {/* atomic: the count is said whole ("2 chosen - at most 30."), not only the number that changed */}
      <div id={`${id}-count`} className="field-hint" aria-live="polite" aria-atomic="true">
        {chosen.length} chosen - at most {max}.
      </div>
    </fieldset>
  );
}
