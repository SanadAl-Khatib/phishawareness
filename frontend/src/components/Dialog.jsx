import React, { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { focusBack } from "../hooks.js";
import { holdInert } from "../modality.js";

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
// * `side` (Phase 8, P1 - a person's drawer, N756): the same dialog as a panel
//   at the side, in the drawer's own frame; its caller draws its heading and
//   names it by `labelledBy`; a click beside it, on its scrim, closes it too.
// * `hideTitle` (Phase 8, F8 - the command palette): its title is for a screen reader only; `className` for its box.
// * `closeOutside` (B4-5, N1517 - the command palette, on a touch phone): a press that begins and ends on its backdrop
//   closes it, as the side panel's scrim does; every other modal keeps its backdrop for the page.
const STOPS = ["input", "select", "textarea", "button"].map((tag) => `${tag}:not([disabled])`)
  .concat("a[href]", '[tabindex]:not([tabindex="-1"])').join(", ");

// The stop a control is, in the browser's own Tab order (review A4, FX39,
// N456): a group of radio buttons (one name, one form) is ONE stop - its
// checked radio, or its first while none is checked; the arrow keys move
// inside it. `all`: the dialog's controls that can take the focus (anything
// else - the box itself, the page - is its own).
function stopOf(el, all) {
  if (el?.type !== "radio" || !el.name || !all.includes(el)) return el;
  const group = all.filter((r) => r.type === "radio" && r.name === el.name && r.form === el.form);
  return group.find((r) => r.checked) || group[0];
}

// The console's open dialogs, lowest first (review A2, FX21): only the top
// one is live. One may close while another is above it (the code to go on
// opened over "Mark reviewed", whose answer came first): it then does not move
// the focus - the one above does, when it closes, and the focus goes where the
// lower one came from. What each holds inert is counted (modality.js, X1): the
// page comes back only when nothing modal holds it any more.
const shown = [];

// The control a click was on, for that click's own turn of the page's work (A56b-6, N1939): Safari on a Mac and an
// iPhone, and Firefox on macOS, give a clicked or tapped button no focus - its nearest focusable ancestor (`main`, a
// ScrollBox, a dialog's box) or the page body takes it - and a dialog it opened closed there (A56-9: the body to the
// view's name), the person's place lost (F57-1: the ancestor too). A click is heard first (the
// document's capture phase) and its nearest control kept until the page's NEXT TASK (F56c-1, N1945): for a click a
// person makes, the browser runs the microtasks queued by each listener as soon as it returns - before React's own
// listener, on the root, is called - and React then draws what the click's handler opened in a microtask of its own;
// all of it before any task. Microtasks alone were let go before React heard the click (only a script's click waits
// for the whole dispatch). A dialog drawn in a later task - a timer the handler set (queued after this one), a key, a
// request's answer - takes nothing from it.
const CONTROLS = "button, a[href], input, select, textarea, summary, [tabindex]";
let clicked = null;
document.addEventListener("click", (e) => {
  const control = e.target instanceof Element ? e.target.closest(CONTROLS) : null;
  clicked = control;
  setTimeout(() => { if (clicked === control) clicked = null; }, 0);
}, true);

export default function Dialog({ title, labelledBy, describedBy, onCancel, side = false, hideTitle = false,
                                 closeOutside = false, className = "", children }) {
  // where the focus was - read while this first renders, before the commit
  // moves it (StillThere, review FX6) - and the shell around it. Where the
  // focus sits on what HOLDS the control a click of this turn was on, that
  // control: the browser gave it no focus (A56b-6) and focused its nearest
  // focusable ancestor instead - `main`, a table's box, a dialog's box - or,
  // with none, the page body (F57-1, N2180); Chrome's focused button holds
  // itself
  const [before] = useState(() => {
    const now = document.activeElement;
    return clicked?.isConnected && (!now || now.contains(clicked)) ? clicked : now;
  });
  const [host] = useState(() => before?.closest?.(".shell") || document.querySelector(".shell") || document.body);
  const scrim = useRef(null);
  const box = useRef(null);
  const pressed = useRef(false);     // the side panel's scrim: where the press began (RR6) ...
  const released = useRef(false);    // ... and where it ended (X7)
  const cancel = useRef(onCancel);          // whatever render it is when Escape comes
  cancel.current = onCancel;
  const titleId = useId();

  useEffect(() => {
    const me = { before };
    // everything of the shell but this dialog - held, never taken: another holder may count on it too (X1)
    const letGo = holdInert([...host.children].filter((el) => el !== scrim.current));
    shown.push(me);
    box.current.querySelector(STOPS)?.focus();
    return () => {
      letGo();
      const at = shown.indexOf(me);
      shown.splice(at, 1);
      if (at < shown.length) {
        // not on top (FX21): the dialog above keeps the focus - and where it goes back to is where this one
        // came from
        shown[at].before = me.before;
        return;
      }
      focusBack(me.before);                 // gone from the page meanwhile: to the view (FX22)
    };
  }, [host, before]);

  // Keys are heard on the document: the focus may be on the page (after a click
  // on the backdrop, or coming back from the browser's own controls).
  useEffect(() => {
    function onKey(e) {
      if (box.current.closest("[inert]")) return;       // "Still there?" is above this dialog: the keys are its own
      if (e.defaultPrevented) return;                   // a key something else already answered is not this dialog's (RR9)
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();        // it is this dialog's answer - nothing behind it closes
        cancel.current();
        return;
      }
      if (e.key !== "Tab") return;
      const all = [...box.current.querySelectorAll(STOPS)];
      const stops = all.filter((el) => stopOf(el, all) === el);
      const first = stops[0];
      const last = stops[stops.length - 1];
      const at = stopOf(document.activeElement, all);         // a radio is where its group's stop is
      const leaving = e.shiftKey ? at === first || at === box.current : at === last;
      if (leaving || !box.current.contains(at)) {
        e.preventDefault();
        (e.shiftKey ? last : first)?.focus();
      }
    }
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  if (side) {
    return createPortal(
      // the scrim is a mouse's way out (a click on it, not on the panel); Escape is the keyboard's
      // a press that starts AND ends on the scrim - not a drag that began in the panel (FR1, RR6), nor one that began
      // beside it and ended in it (X7: the browser gives that click to the scrim, the parent of both)
      <div className="drawer-scrim" ref={scrim} onPointerDown={(e) => { pressed.current = e.target === scrim.current; }}
           onPointerUp={(e) => { released.current = e.target === scrim.current; }}
           onClick={(e) => e.target === scrim.current && pressed.current && released.current && cancel.current()}>
        <div className="drawer" role="dialog" aria-modal="true" ref={box} tabIndex={-1}
             aria-labelledby={labelledBy} aria-describedby={describedBy}>
          {children}
        </div>
      </div>,
      host,
    );
  }
  // the backdrop, where `closeOutside`: a tap there - a press begun and ended on it, never a drag out of the box
  const outside = closeOutside ? {
    onPointerDown: (e) => { pressed.current = e.target === scrim.current; },
    onPointerUp: (e) => { released.current = e.target === scrim.current; },
    onClick: (e) => e.target === scrim.current && pressed.current && released.current && cancel.current(),
  } : {};
  return createPortal(
    <div className="modal-scrim" ref={scrim} {...outside}>
      {/* tabIndex: a click on the dialog's text keeps the focus in it */}
      <div className={`modal panel ${className}`.trim()} role="dialog" aria-modal="true" ref={box} tabIndex={-1}
           aria-labelledby={titleId} aria-describedby={describedBy}>
        <div className="panel-body">
          <h2 id={titleId} className={hideTitle ? "sr-only" : undefined}>{title}</h2>
          {children}
        </div>
      </div>
    </div>,
    host,
  );
}
