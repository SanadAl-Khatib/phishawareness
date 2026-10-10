import React, { useEffect, useId, useRef, useState } from "react";

// A modal dialog inside the console (Phase 6b; WAI-ARIA dialog pattern), as
// "Still there?" is one: the page behind is covered, the focus starts inside
// - on the first field, else the first button - Tab stays inside, Escape
// cancels, and on closing the focus goes back where it was. It is rendered
// inside the console's shell, so "Still there?" (which makes the shell inert)
// shows above it. `title` names it; `describedBy`: the id of the text in it
// that says what it does.
const STOPS = "input, select, textarea, button, a[href]";

export default function Dialog({ title, describedBy, onCancel, children }) {
  // where the focus was - read while this first renders, before the commit
  // moves it (StillThere, review FX6)
  const [before] = useState(() => document.activeElement);
  const box = useRef(null);
  const titleId = useId();

  useEffect(() => {
    box.current.querySelector(STOPS)?.focus();
    return () => before?.focus?.();           // gone from the page meanwhile: nothing happens
  }, [before]);

  function onKeyDown(e) {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();          // it is this dialog's answer - nothing behind it closes
      onCancel();
      return;
    }
    if (e.key !== "Tab") return;
    const stops = box.current.querySelectorAll(STOPS);
    const first = stops[0];
    const last = stops[stops.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  return (
    <div className="modal-scrim">
      <div className="modal panel" role="dialog" aria-modal="true" ref={box} onKeyDown={onKeyDown}
           aria-labelledby={titleId} aria-describedby={describedBy}>
        <div className="panel-body">
          <h2 id={titleId}>{title}</h2>
          {children}
        </div>
      </div>
    </div>
  );
}
