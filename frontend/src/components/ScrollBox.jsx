import React, { useRef } from "react";

// A table wider than the screen scrolls in a box of its own (Phase 8, T1 - the user's answer of 29 Nov: "tables
// scroll inside a named, focusable box", as Trends' table and the portal's do): a region the keyboard reaches - Tab to
// it, then the arrow keys scroll it (axe's scrollable-region-focusable) - named by its panel's heading (`labelledBy`)
// or, where the panel holds more than the table, by its own words (`label`). `.scroll-x` positions it: what is placed
// absolutely in it stays inside (FB1).
// A control in it that takes the focus BY THE KEYBOARD is brought wholly into the box's sight, its focus ring with it
// (the seventh browser look's B7-1: a browser does not scroll a control that is partly in view - at 360 px a status
// select was left with 11 of its 92 px in the box): the box alone scrolls, just enough, never the page. A pointer's
// press moves nothing - what was pressed is where the person put it. Told by HOW the focus came, as the browser shows
// it (`:focus-visible`: the keyboard's, or a script's after a key - and a text field's, which awaits the keyboard
// anyway), never by a timer: a finger's tap gives the focus when the finger lifts, long after its pointerdown (F58r-3).
const RING = 4;            // the focus ring outside a control: 2 px of outline, 2 px of offset (styles.css :focus-visible)
// the focus shown as the keyboard's - a browser without `:focus-visible` (it throws): as the keyboard's
function shownAsKeyboard(el) {
  try {
    return el.matches(":focus-visible");
  } catch {
    return true;
  }
}

// how far the box must scroll for `el` to be wholly in its sight - 0 when it is; one wider than the box: its start
export function intoSight(box, el) {
  const view = box.getBoundingClientRect();
  const left = view.left + box.clientLeft;
  const right = left + box.clientWidth;
  const r = el.getBoundingClientRect();
  if (r.width + 2 * RING > box.clientWidth || r.left - RING < left) return r.left - RING - left;
  if (r.right + RING > right) return r.right + RING - right;
  return 0;
}

export default function ScrollBox({ labelledBy, label, className = "", style, children }) {
  const box = useRef(null);
  function onFocus(e) {
    if (e.target === box.current || !shownAsKeyboard(e.target)) return;
    const move = intoSight(box.current, e.target);
    if (move) box.current.scrollLeft += move;
  }
  return (
    <div className={className ? `scroll-x ${className}` : "scroll-x"} role="region" tabIndex={0} ref={box}
         aria-labelledby={labelledBy} aria-label={labelledBy ? undefined : label} style={style}
         onFocus={onFocus}>
      {children}
    </div>
  );
}
