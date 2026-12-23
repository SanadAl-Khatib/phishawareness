import React from "react";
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
// character, which no database is given, or whose address or id is longer than its column (N3779), syncs the rest, and
// counts it): `counts` - [how many, "recipient(s)"] pairs,
// said in their order where above 0 - and `source`, where the text came from; `more`: another reason there may be. ""
// when none is above 0, or the server sent none (an older one): nothing new is said. The server log names which (the
// record, masked, and its text).
export function notSyncedSaid(counts, source, more = "") {
  const left = counts.filter(([n]) => n > 0).map(([n, what]) => `${n} ${what}`);
  return left.length ? `Not synced: ${left.join(" and ")} - a text of theirs in ${source} holds a NUL character (0x00) `
    + `or is too long, so it cannot be stored${more}. The server log says which.` : "";
}

// Copy says what it did (A56b-8, the manager's call N1818), as the console's other Copy buttons (the two-step key's,
// the recovery codes') and the portal's do: "Copied." - or, where the browser has no clipboard (a page not served over
// HTTPS) or refuses, how to copy it by hand (`what` names what to select): the value stays on screen. The words go to
// `onSaid`, the line under the button's row (CopyRow). The button is NAMED for what it copies (`name`), its word first
// - "Copy webhook address" (C-LAST-2, as N1823 named the secrets' buttons: a list of buttons told "Copy, Copy, Copy")
// - and its word stays "Copy" (A56c-7): the line says "Copied.", and a name changed under a screen reader while it is
// on the button would be said again over it, or not at all.
function Copy({ text, what, name, onSaid }) {
  return (
    <button className="btn-ghost btn-sm" aria-label={`Copy ${name}`} onClick={async () => {
      try {
        await navigator.clipboard.writeText(text);
        onSaid("Copied.");
      } catch {
        // no clipboard (a page not served over HTTPS), or the browser refused
        onSaid(`Could not copy it - select the ${what} and copy it yourself.`);
      }
    }}>Copy</button>
  );
}

// A row with a Copy button - `className` its look, `children` what comes before the button, `after` what comes after
// it, `name` what the button copies (its name) - and under the row the line that says what Copy did: a status region
// there from the start, said with the house's useSaid (the same words twice are said twice). Drawn afresh for a new
// text (the key): a new value starts with nothing said - "Copied." of the old one, or of a snippet that held it, is
// never left beside it.
export function CopyRow(props) {
  return <CopyRowOf key={props.text} {...props} />;
}
function CopyRowOf({ text, what, name, className, children, after = null }) {
  const [said, say] = useSaid();
  return (
    <>
      <div className={className}>{children}<Copy text={text} what={what} name={name} onSaid={say} />{after}</div>
      <div role="status" className="copy-said">{said}</div>
    </>
  );
}
