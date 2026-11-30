import React, { useEffect, useId, useRef, useState } from "react";
import { listen } from "../notify.js";
import Announce from "./Announce.jsx";

const MOST = 3;

// The clocks of the shown toasts, kept outside React's state (a timer is no render): each goes when its time is over;
// while the stack is pointed at or holds the focus, every time stands still, and goes on with what was left. A toast
// with Undo has no clock (F5b): it stays until it is used, dismissed - or replaced by a newer one with Undo.
function clockedStack(setShown) {
  let list = [];
  const clocks = new Map();                   // id -> { timer, until } running, or { timer: null, left } standing
  let pointed = false;
  let focused = false;
  const show = (next) => {
    list = next;
    setShown(next);
  };
  const forget = (id) => {
    clearTimeout(clocks.get(id)?.timer);
    clocks.delete(id);
  };
  const drop = (id) => {
    forget(id);
    show(list.filter((t) => t.id !== id));
  };
  const run = (id, ms) => clocks.set(id, { timer: setTimeout(() => drop(id), ms), until: Date.now() + ms });
  const held = () => pointed || focused;
  return {
    add(toast) {
      // one Undo at a time: a newer one takes the older one's place
      const next = [toast, ...list.filter((t) => !(toast.undo && t.undo))];
      for (const gone of next.slice(MOST)) forget(gone.id);   // the oldest goes
      show(next.slice(0, MOST));
      if (toast.ms === null) return;
      if (held()) clocks.set(toast.id, { timer: null, left: toast.ms });
      else run(toast.id, toast.ms);
    },
    focused: () => focused,
    drop,
    hold(kind, on) {
      const was = held();
      if (kind === "pointed") pointed = on;
      else focused = on;
      if (!was && held()) {
        for (const [id, clock] of clocks) {
          clearTimeout(clock.timer);
          clocks.set(id, { timer: null, left: Math.max(0, clock.until - Date.now()) });
        }
      } else if (was && !held()) {
        for (const [id, clock] of clocks) run(id, clock.left);
      }
    },
    end() {
      for (const id of [...clocks.keys()]) forget(id);
    },
  };
}

// a toast's sentence for a screen reader: its words - and, with Undo, how to reach it (F5b)
const sentenceOf = (toast) => (toast.undo ? `${toast.text} Press F8 to reach Undo.` : toast.text);

// The toasts' stack (Phase 8, F5 - notify.js): at most three, the newest first. Each toast's sentence is said by ONE
// polite region - put in after it is on the page (Announce, J2), a new one for each toast, so the same words are said
// again; the stack is no region (its buttons are not read as news). A toast never takes the focus by itself; F8 takes
// it to the Undo shown, from anywhere in the page that is not held out of reach (F5b: the stack is last in the Tab
// order). Undo puts back and goes; Dismiss lets it go; the focus that went to either goes back where it came from (so
// does a focus left on a toast that went).
export default function Toasts() {
  const [shown, setShown] = useState([]);
  const [latest, setLatest] = useState(null);        // the last toast that came: the region says it
  const stack = useRef(null);
  if (stack.current === null) stack.current = clockedStack(setShown);
  const box = useRef(null);
  const cameFrom = useRef(null);              // what had the focus before it came into the stack
  useEffect(() => {
    const own = stack.current;
    const stop = listen((toast) => {
      own.add(toast);
      setLatest(toast);
    });
    return () => {
      stop();
      own.end();
    };
  }, []);
  // the focus was on a toast that has gone (Undo pressed, the oldest pushed out): back where it came from
  useEffect(() => {
    if (!stack.current.focused() || box.current.contains(document.activeElement)) return;
    stack.current.hold("focused", false);
    const back = cameFrom.current;
    cameFrom.current = null;
    if (document.activeElement === document.body && back?.isConnected) back.focus();
  });
  // F8: to the Undo shown - never into a page held out of reach (a dialog over it, "Still there?")
  useEffect(() => {
    function onKey(e) {
      if (e.key !== "F8" || e.ctrlKey || e.altKey || e.shiftKey || e.metaKey) return;
      const button = box.current?.querySelector(".toast-undo");
      if (!button || box.current.closest("[inert]")) return;
      e.preventDefault();
      button.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  // its button is there only while the toast is: there is nothing to press after it went
  const undo = (toast) => {
    stack.current.drop(toast.id);
    toast.undo();
  };
  const dismiss = (toast) => stack.current.drop(toast.id);
  const ids = useId();
  const saying = latest && shown.some((t) => t.id === latest.id) ? latest : null;
  return (
    <>
    <Announce key={saying ? saying.id : 0} className="sr-only toasts-said" text={saying ? sentenceOf(saying) : ""} />
    <div className="toasts" ref={box}
         onMouseEnter={() => stack.current.hold("pointed", true)}
         onMouseLeave={() => stack.current.hold("pointed", false)}
         onFocus={(e) => {
           if (e.currentTarget.contains(e.relatedTarget)) return;
           cameFrom.current = e.relatedTarget;
           stack.current.hold("focused", true);
         }}
         onBlur={(e) => {
           if (!e.currentTarget.contains(e.relatedTarget)) stack.current.hold("focused", false);
         }}>
      {shown.map((toast) => (
        <div key={toast.id} className="toast">
          <span id={`${ids}-${toast.id}`}>{toast.text}</span>
          {toast.undo && (
            <>
              {/* described by its toast's words: reached later by Tab or F8, it says what it undoes (A-13) */}
              <button type="button" className="btn btn-xs toast-undo" aria-keyshortcuts="F8"
                      aria-describedby={`${ids}-${toast.id}`} onClick={() => undo(toast)}>Undo</button>
              <kbd aria-hidden="true">F8</kbd>
              <button type="button" className="btn-ghost btn-xs" aria-label={`Dismiss: ${toast.text}`}
                      onClick={() => dismiss(toast)}>
                <span aria-hidden="true">{"\u00d7"}</span>
              </button>
            </>
          )}
        </div>
      ))}
    </div>
    </>
  );
}
