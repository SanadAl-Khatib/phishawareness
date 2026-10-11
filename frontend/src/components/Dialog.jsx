import React, { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";

// A modal dialog of the console (Phase 6b; WAI-ARIA dialog pattern), as "Still
// there?" is one. `title` names it; `describedBy`: the id of the text in it
// that says what it does.
// * It is rendered at the top of the console's shell, not where it is used: a
//   panel that animates or is transformed would otherwise be the frame of its
//   fixed backdrop, which then covers that panel only (review FX1). Inside the
//   shell still, so "Still there?" - which makes the shell inert - is above it.
// * While it is open the rest of the shell is inert: nothing behind it can be
//   reached by keyboard, pointer or a screen reader's cursor.
// * The focus starts on its first field (else its first button) and Tab stays
//   inside; Escape cancels - wherever the focus is (a click on the backdrop
//   leaves it on the page); on closing the focus goes back where it was.
const STOPS = ["input", "select", "textarea", "button"].map((tag) => `${tag}:not([disabled])`)
  .concat("a[href]", '[tabindex]:not([tabindex="-1"])').join(", ");

export default function Dialog({ title, describedBy, onCancel, children }) {
  // where the focus was - read while this first renders, before the commit
  // moves it (StillThere, review FX6) - and the shell around it
  const [before] = useState(() => document.activeElement);
  const [host] = useState(() => before?.closest?.(".shell") || document.querySelector(".shell") || document.body);
  const scrim = useRef(null);
  const box = useRef(null);
  const cancel = useRef(onCancel);          // whatever render it is when Escape comes
  cancel.current = onCancel;
  const titleId = useId();

  useEffect(() => {
    const behind = [...host.children].filter((el) => el !== scrim.current && !el.hasAttribute("inert"));
    behind.forEach((el) => el.setAttribute("inert", ""));
    box.current.querySelector(STOPS)?.focus();
    return () => {
      behind.forEach((el) => el.removeAttribute("inert"));
      before?.focus?.();                    // gone from the page meanwhile: nothing happens
    };
  }, [host, before]);

  // Keys are heard on the document: the focus may be on the page (after a click
  // on the backdrop, or coming back from the browser's own controls).
  useEffect(() => {
    function onKey(e) {
      if (box.current.closest("[inert]")) return;       // "Still there?" is above this dialog: the keys are its own
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();        // it is this dialog's answer - nothing behind it closes
        cancel.current();
        return;
      }
      if (e.key !== "Tab") return;
      const stops = box.current.querySelectorAll(STOPS);
      const first = stops[0];
      const last = stops[stops.length - 1];
      const at = document.activeElement;
      const leaving = e.shiftKey ? at === first || at === box.current : at === last;
      if (leaving || !box.current.contains(at)) {
        e.preventDefault();
        (e.shiftKey ? last : first)?.focus();
      }
    }
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  return createPortal(
    <div className="modal-scrim" ref={scrim}>
      {/* tabIndex: a click on the dialog's text keeps the focus in it */}
      <div className="modal panel" role="dialog" aria-modal="true" ref={box} tabIndex={-1}
           aria-labelledby={titleId} aria-describedby={describedBy}>
        <div className="panel-body">
          <h2 id={titleId}>{title}</h2>
          {children}
        </div>
      </div>
    </div>,
    host,
  );
}
