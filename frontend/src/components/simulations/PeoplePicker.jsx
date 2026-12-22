import React, { useId, useState } from "react";
import { hasNamesake } from "./run.js";

// The people of a run, picked one by one (Phase 9c, R10-a; decision 5): a search by name or department over the
// active people of the roster, the first SHOWN of those found, and those picked - at most `cap`, the people a
// run may have. `chosen`: their ids.
// Two of one name are told apart by their address (the thirteenth check's model-1).
export const SHOWN = 12;

export default function PeoplePicker({ people, chosen, cap, onChange }) {
  const id = useId();
  const [words, setWords] = useState("");
  const wanted = words.trim().toLowerCase();
  const found = people.filter((p) => `${p.full_name} ${p.department}`.toLowerCase().includes(wanted));
  const picked = people.filter((p) => chosen.includes(p.id));
  const full = picked.length >= cap;
  const address = (p) => (hasNamesake(p, people) ? `, ${p.email}` : "");
  const drop = (pid) => onChange(chosen.filter((x) => x !== pid));

  return (
    <div className="field">
      <label htmlFor={`${id}-find`}>Find people</label>
      <input id={`${id}-find`} className="input" type="search" autoComplete="off" value={words}
             placeholder="A name or a department" onChange={(e) => setWords(e.target.value)} />
      <fieldset className="field" style={{ marginTop: 10 }}>
        <legend>{picked.length} of at most {cap} picked</legend>
        {found.slice(0, SHOWN).map((p) => (
          <label key={p.id} className="check">
            <input type="checkbox" checked={chosen.includes(p.id)} disabled={full && !chosen.includes(p.id)}
                   onChange={(e) => (e.target.checked ? onChange([...chosen, p.id]) : drop(p.id))} />
            {" "}{p.full_name} <span className="faint">{p.department}{address(p)}</span>
          </label>
        ))}
        {!found.length && <p className="faint">Nobody on the roster matches.</p>}
        {found.length > SHOWN && (
          <p className="faint">{found.length - SHOWN} more - type a name or a department to find them.</p>
        )}
      </fieldset>
      {picked.length > 0 && (
        <p style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center", margin: 0 }}>
          <span className="field-hint">Picked:</span>
          {picked.map((p) => (
            <button key={p.id} type="button" className="btn btn-xs" aria-label={`Remove ${p.full_name}${address(p)}`}
                    onClick={() => drop(p.id)}>
              {p.full_name}{address(p)} <span aria-hidden="true">&times;</span>
            </button>
          ))}
        </p>
      )}
    </div>
  );
}
