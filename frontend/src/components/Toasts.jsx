import React, { useEffect, useRef, useState } from "react";
import { listen } from "../notify.js";

const MOST = 3;

// The clocks of the shown toasts, kept outside React's state (a timer is no render): each goes when its time is over;
// while the stack is pointed at or holds the focus, every time stands still, and goes on with what was left.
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
      const next = [toast, ...list];
      for (const gone of next.slice(MOST)) forget(gone.id);   // the oldest goes, its Undo with it
      show(next.slice(0, MOST));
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

// The toasts' stack (Phase 8, F5 - notify.js): ONE polite region, on the page from the start (a toast in it is said;
// none is a region of its own - some readers would say it twice); at most three, the newest first. A toast never takes
// the focus. Undo puts back and goes - after the toast's time it does nothing - and the focus that went to it goes back
// where it came from (so does a focus left on a toast that went).
export default function Toasts() {
  const [shown, setShown] = useState([]);
  const stack = useRef(null);
  if (stack.current === null) stack.current = clockedStack(setShown);
  const box = useRef(null);
  const cameFrom = useRef(null);              // what had the focus before it came into the stack
  useEffect(() => {
    const own = stack.current;
    const stop = listen((toast) => own.add(toast));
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
  // its button is there only while the toast is: after its time, there is nothing to press
  const undo = (toast) => {
    stack.current.drop(toast.id);
    toast.undo();
  };
  return (
    <div className="toasts" aria-live="polite" ref={box}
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
          <span>{toast.text}</span>
          {toast.undo && <button type="button" className="btn btn-xs" onClick={() => undo(toast)}>Undo</button>}
        </div>
      ))}
    </div>
  );
}
