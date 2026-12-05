import React, { useState } from "react";
import { useSaid } from "../../hooks.js";

export function timeAgo(iso) {
  if (!iso) return "never";
  const secs = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (secs < 60) return "just now";
  const mins = secs / 60;
  if (mins < 60) return `${Math.floor(mins)} min ago`;
  const hrs = mins / 60;
  if (hrs < 24) return `${Math.floor(hrs)} h ago`;
  return `${Math.floor(hrs / 24)} d ago`;
}

// What a sync could not take, in words (N1816 - S11's `3e6fd37`: a sync passes over the ONE record whose text holds a NUL
// character, which no database is given, syncs the rest, and counts it): `counts` - [how many, "recipient(s)"] pairs,
// said in their order where above 0 - and `source`, where the text came from. "" when none is above 0, or the server
// sent none (an older one): nothing new is said. The server log names which (the record, masked, and its text).
export function notSyncedSaid(counts, source) {
  const left = counts.filter(([n]) => n > 0).map(([n, what]) => `${n} ${what}`);
  return left.length ? `Not synced: ${left.join(" and ")} - a text of theirs in ${source} holds a NUL character (0x00), `
    + "which cannot be stored. The server log says which." : "";
}

// Copy says what it did (A56b-8, the manager's call N1818), as the console's other Copy buttons (the two-step key's,
// the recovery codes') and the portal's do: "Copied." - or, where the browser has no clipboard (a page not served over
// HTTPS) or refuses, how to copy it by hand (`what` names what to select): the value stays on screen. The words go to
// `onSaid`, the line under the button's row (CopyRow); the button's own word still turns to "Copied" for a moment.
function Copy({ text, what, onSaid }) {
  const [done, setDone] = useState(false);
  return (
    <button className="btn-ghost btn-sm" onClick={async () => {
      try {
        await navigator.clipboard.writeText(text);
        setDone(true); setTimeout(() => setDone(false), 1500);
        onSaid("Copied.");
      } catch {
        // no clipboard (a page not served over HTTPS), or the browser refused
        onSaid(`Could not copy it - select the ${what} and copy it yourself.`);
      }
    }}>{done ? "Copied" : "Copy"}</button>
  );
}

// A row with a Copy button - `className` its look, `children` what comes before the button, `after` what comes after
// it - and under the row the line that says what Copy did: a status region there from the start, said with the
// house's useSaid (the same words twice are said twice). Drawn afresh for a new text (the key): a new value starts with
// nothing said - "Copied." of the old one, or of a snippet that held it, is never left beside it.
export function CopyRow(props) {
  return <CopyRowOf key={props.text} {...props} />;
}
function CopyRowOf({ text, what, className, children, after = null }) {
  const [said, say] = useSaid();
  return (
    <>
      <div className={className}>{children}<Copy text={text} what={what} onSaid={say} />{after}</div>
      <div role="status" className="copy-said">{said}</div>
    </>
  );
}
