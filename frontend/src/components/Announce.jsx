import React, { useEffect, useRef, useState } from "react";

// A polite live region filled just AFTER it is on screen: one that appears with its text is not announced (a page
// opened inside the last quarter of an hour). App's two sit outside the shell, which is inert while "Still there?"
// shows (review FX13).
// A text it has when it is first drawn is put in only after the region has been in the page a moment (a timer: a
// region and its text put in in one task - as a screen's first draw does in a real browser - is not announced as a
// rule: BD50-1; the user's Gate 2 answer J2, N906); a later change is said at once, as before. Out of App.jsx since
// Phase 8 (F5b, F6b): the toasts' sentence and a view's loading words are said by it too - those as a status region
// (`role`).
export const FIRST_SAY_MS = 100;
export default function Announce({ text, className, role }) {
  const [said, setSaid] = useState("");
  const up = useRef(false);           // the region has been in the page a moment
  useEffect(() => {
    if (up.current) {
      setSaid(text);
      return undefined;
    }
    const timer = setTimeout(() => { up.current = true; setSaid(text); }, FIRST_SAY_MS);
    return () => clearTimeout(timer);
  }, [text]);
  return <span className={className} role={role} aria-live="polite">{said}</span>;
}
