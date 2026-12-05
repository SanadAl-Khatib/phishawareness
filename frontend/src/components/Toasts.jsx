import React, { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { focusBack } from "../hooks.js";
import { listen } from "../notify.js";
import Announce from "./Announce.jsx";

const MOST = 3;

// A toast that comes, on the stack (the newest first). One Undo at a time: a newer one takes the older one's place
// (F5b). At most three: when a fourth comes, the oldest toast WITHOUT Undo goes - an Undo stays until it is used,
// dismissed or replaced (N1550: with no clock, three exports would otherwise push it out, and it is the one toast that
// does something). No toast has a clock (A-12 = N1405, the user's answer of 30 Nov): besides these two rules, only its
// Dismiss, its Undo and a move to another view, organisation or account (App draws a new stack) take one away.
function stacked(list, toast) {
  const next = [toast, ...list.filter((t) => !(toast.undo && t.undo))];
  for (let i = next.length - 1; next.length > MOST && i >= 0; i -= 1) {
    if (!next[i].undo) next.splice(i, 1);
  }
  return next;
}

// a toast's sentence for a screen reader: its words - and, with Undo, how to reach it (F5b); without Undo, how to reach
// its Dismiss when it is the toast told so (A56-7)
const sentenceOf = (toast, told) => {
  if (toast.undo) return `${toast.text} Press F8 to reach Undo.`;
  return told ? `${toast.text} Press F8 to reach Dismiss.` : toast.text;
};

// a pointer that went down for a screen reader's press, as React Aria knows them (`isVirtualPointerEvent`): one of no
// size - but on Android, where a finger's touch can have none - or TalkBack's 1 x 1 "mouse" with no pressure (A56c-3)
const virtualPointer = (e) => (e.width === 0 && e.height === 0 && !/Android/i.test(navigator.userAgent || ""))
  || (e.width === 1 && e.height === 1 && e.pressure === 0 && e.detail === 0 && e.pointerType === "mouse");

// The toasts' stack (Phase 8, F5 - notify.js): at most three, the newest first, each until it is dismissed (A-12).
// Each toast's sentence is said by ONE polite region - put in after it is on the page (Announce, J2), a new one for
// each toast, so the same words are said again; the stack is no region (its buttons are not read as news). A toast
// never takes the focus by itself; F8 takes it to the Undo shown - else to the newest toast's Dismiss (A-4: one with
// no Undo stays until it is dismissed) - from anywhere in the page that is not held out of reach (F5b: the stack is
// last in the Tab order); that one button says so (aria-keyshortcuts) - read only once a person is on it, so the first
// toast said on the stack while no Undo is shown says it too (A56-7). Undo puts back and goes; Dismiss lets it
// go; the focus that went to either goes back where it came from (so does a focus left on a toast that went) - or,
// that gone or never there, to the view's heading: never to the page body (A-12, the rule of A-14 and T8;
// hooks.focusBack). Pressed by a pointer, the page does not move under it (A56b-5, as the portal's N1750): in a short
// window the toasts are at the content's end (A56-1), and a focus() that scrolls threw the page back up, away from the
// other toasts - back without scrolling, that gone or never there the heading without scrolling (A56c-3, N1948). A
// press is a pointer's only when a real pointer went down on that same button just before (N1947): a screen reader's
// press can carry a click count too, and is the keyboard's.
export default function Toasts() {
  const [shown, setShown] = useState([]);
  const [latest, setLatest] = useState(null);        // the last toast that came: the region says it
  const [hint, setHint] = useState({ judged: null, told: null });   // F8 to a Dismiss said: with which toast (A56-7)
  const box = useRef(null);
  const holds = useRef(false);                // the focus is in the stack
  const cameFrom = useRef(null);              // what had the focus before it came into the stack
  const byPointer = useRef(false);            // a Dismiss or Undo pressed by a pointer (A56b-5, A56c-3)
  const downOn = useRef(null);                // the button a real pointer last went down on (A56c-3)
  useEffect(() => listen((toast) => {
    setShown((list) => stacked(list, toast));
    setLatest(toast);
  }), []);
  // the focus was on a toast that has gone (Undo or Dismiss pressed, pushed out): back where it came from. A press is
  // read by the draw that follows it, and by no later one: a toast pushed out later was taken by no press
  useEffect(() => {
    const pointer = byPointer.current;
    byPointer.current = false;
    if (!holds.current || box.current.contains(document.activeElement)) return;
    holds.current = false;
    const back = cameFrom.current;
    cameFrom.current = null;
    if (document.activeElement === document.body) focusBack(back, { byPointer: pointer });
  });
  // F8: to the Undo shown, else to the newest toast's Dismiss (A-4) - never into a page held out of reach (a dialog
  // over it, "Still there?")
  useEffect(() => {
    function onKey(e) {
      if (e.key !== "F8" || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
      const button = box.current?.querySelector(".toast-undo") || box.current?.querySelector(".toast-dismiss");
      if (!button || box.current.closest("[inert]")) return;
      e.preventDefault();
      button.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  // The room the stack takes at the window's foot (B4-3, N1516 - toasts that stay must never cover what has the focus):
  // its band's height, kept free while toasts are shown - the content keeps that much room at its end, and its controls
  // a margin as tall at their foot, so one that takes the focus is scrolled clear of the stack (styles.css reads
  // `--toasts-room`); a control that has the focus when a toast comes over it is scrolled clear too. Measured again
  // when the window or the stack changes size; nothing kept once the stack is gone.
  useLayoutEffect(() => {
    const root = document.documentElement;
    function measure() {
      const band = box.current?.getBoundingClientRect();
      const height = band && band.height ? Math.max(0, Math.ceil(window.innerHeight - band.top)) : 0;
      root.style.setProperty("--toasts-room", `${height}px`);
      return height;
    }
    const height = measure();
    const focused = document.activeElement;
    if (height && focused?.closest?.(".main") && focused.getBoundingClientRect().bottom > window.innerHeight - height) {
      focused.scrollIntoView?.({ block: "nearest" });
    }
    window.addEventListener("resize", measure);
    const sized = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(measure);
    sized?.observe(box.current);
    return () => {
      window.removeEventListener("resize", measure);
      sized?.disconnect();
    };
  }, [shown]);
  useLayoutEffect(() => () => document.documentElement.style.removeProperty("--toasts-room"), []);
  // its button is there only while the toast is: there is nothing to press after it went
  const drop = (id) => setShown((list) => list.filter((t) => t.id !== id));
  const undo = (toast) => {
    drop(toast.id);
    toast.undo();
  };
  // a press of Dismiss or Undo is a pointer's when a real pointer went down on that same button just before and its
  // click has a count (A56c-3, N1947): a key's (Enter, Space) has none, and a screen reader's may have one (NVDA and JAWS
  // with Firefox, TalkBack) - with no pointer gone down on the button, or a virtual one: then it is the keyboard's
  const pointerDown = (e) => { downOn.current = virtualPointer(e) ? null : e.currentTarget; };
  const pressed = (e) => { byPointer.current = e.detail > 0 && downOn.current === e.currentTarget; };
  const ids = useId();
  const saying = latest && shown.some((t) => t.id === latest.id) ? latest : null;
  const undoShown = shown.some((t) => t.undo);         // F8 goes to it - else to the newest toast's Dismiss (A-4)
  // How F8 reaches a Dismiss is said ONCE on this stack - a view's (A56-7, N1918): with the first toast the region says
  // while no Undo is shown (the toast itself counts: an Undo's sentence names F8 already). Each toast is judged once,
  // when the region first says it: an Undo used later does not have an older toast said again, and of two toasts in
  // one go the one said carries it.
  if (saying && saying.id !== hint.judged) {
    setHint({ judged: saying.id, told: hint.told ?? (undoShown ? null : saying.id) });
  }
  return (
    <>
    <Announce key={saying ? saying.id : 0} className="sr-only toasts-said"
              text={saying ? sentenceOf(saying, saying.id === hint.told) : ""} />
    <div className="toasts" ref={box}
         onFocus={(e) => {
           if (e.currentTarget.contains(e.relatedTarget)) return;
           cameFrom.current = e.relatedTarget;
           holds.current = true;
         }}
         onBlur={(e) => {
           if (!e.currentTarget.contains(e.relatedTarget)) holds.current = false;
         }}>
      {shown.map((toast, at) => (
        <div key={toast.id} className="toast">
          <span id={`${ids}-${toast.id}`}>{toast.text}</span>
          {toast.undo && (
            <>
              {/* described by its toast's words: reached later by Tab or F8, it says what it undoes (A-13) */}
              <button type="button" className="btn btn-xs toast-undo" aria-keyshortcuts="F8"
                      aria-describedby={`${ids}-${toast.id}`} onPointerDown={pointerDown}
                      onClick={(e) => { pressed(e); undo(toast); }}>
                Undo
              </button>
              <kbd aria-hidden="true">F8</kbd>
            </>
          )}
          {/* on every toast - none goes by itself (A-12) */}
          <button type="button" className="btn-ghost btn-xs toast-dismiss" aria-label={`Dismiss: ${toast.text}`}
                  aria-keyshortcuts={!undoShown && at === 0 ? "F8" : undefined} onPointerDown={pointerDown}
                  onClick={(e) => { pressed(e); drop(toast.id); }}>
            <span aria-hidden="true">{"\u00d7"}</span>
          </button>
        </div>
      ))}
    </div>
    </>
  );
}
