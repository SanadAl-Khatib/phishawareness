import { useCallback, useEffect, useMemo, useRef, useState } from "react";

// Stale-response guard (audit M9). Call it when a request starts; the
// function it returns tells whether that request is still the latest one
// made through this guard and the component is still mounted. A slow answer
// for the previous tenant - or for Entra after switching to LDAP - must not
// overwrite a newer one. Use one guard per kind of request.
export function useLatest() {
  const seq = useRef(0);
  const alive = useRef(false);
  useEffect(() => {
    alive.current = true;          // set in setup, not at creation: StrictMode remounts
    return () => { alive.current = false; seq.current += 1; };
  }, []);
  return useCallback(() => {
    const mine = ++seq.current;
    return () => alive.current && mine === seq.current;
  }, []);
}

// A field a password, a connection's secret or a recovery code is typed into (Phase 9c, F-a, N3536 - as the Claude
// key's, N3410 -, and F-c): an UNCONTROLLED input, `ref={field.ref}` and no `value`. React writes a controlled
// input's value into its value ATTRIBUTE, so what was typed stood in the page's HTML - DevTools, a saved copy, a CSS
// attribute selector's reach; here it is in the field's value property alone. `read()` - what the field holds now;
// `empty()` empties it; `focus()` sends the focus to it. While the field is not shown (the directory's other form)
// what was typed is kept in memory, as a state would keep it, and is in the field again when it is.
export function useTypedSecret() {
  const node = useRef(null);
  const kept = useRef("");
  return useMemo(() => ({
    ref: (input) => {
      if (input) input.value = kept.current;
      else if (node.current) kept.current = node.current.value;
      node.current = input;
    },
    read: () => (node.current ? node.current.value : kept.current),
    empty: () => {
      kept.current = "";
      if (node.current) node.current.value = "";
    },
    focus: () => node.current?.focus(),
  }), []);
}

// The field of a connection's stored secret (Phase 9c, SR-11; F-c, TS-4): a text field drawn as dots (styles.css,
// `data-secret`). As a password field it brought the browser's offer to keep the secret, in clear, in its password
// store: Chromium takes a field that a script empties after the save for a changed password (the final security
// review, screens-5). No saved password is filled into a text field either. "off" keeps what is typed out of the
// browser's form history and out of the pages it restores; without a spell check or writing suggestions no service is
// sent it. The password managers that read an attribute of their own are asked to leave it alone.
export const STORED_SECRET = { type: "text", autoComplete: "off", spellCheck: false, autoCapitalize: "off",
  writingsuggestions: "false", "data-secret": "", "data-1p-ignore": "", "data-lpignore": "true", "data-bwignore": "" };

// What a live region says. A region whose text does not change is not
// announced - so the same sentence said twice would be heard once: the
// region is emptied and filled a moment later (review A7). `say("")` empties
// it.
const SAY_AFTER_MS = 100;
export function useSaid() {
  const [text, setText] = useState("");
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  const say = useCallback((next) => {
    clearTimeout(timer.current);
    setText("");
    timer.current = setTimeout(() => setText(next), SAY_AFTER_MS);
  }, []);
  return [text, say];
}

// A view's settings (Phase 8, R1d - People's filters and sort, Trends' weeks, Manage's tab): App's when it hands
// them in with the setter its address follows; the view's own when it is drawn alone (as in a test).
const NO_SETTINGS = Object.freeze({});
export function useSettings(given, onChange) {
  const [own, setOwn] = useState(NO_SETTINGS);
  return onChange ? [given || NO_SETTINGS, onChange] : [own, setOwn];
}

// After a request, move the focus only if the person has not moved it
// elsewhere meanwhile: it is still on the control that started the request,
// or that control is gone and the focus fell to the page body (re-review RL2).
export function focusIsStill(from) {
  const now = document.activeElement;
  return !now || now === document.body || now === from;
}

// The focus goes back to `to` when a dialog closes - unless it has left the
// page meanwhile (review A3, FX22: "Still there?" swapped for the code to go
// on, whose answer then removed it), or cannot take the focus now (A-15 = R-7:
// hidden meanwhile - Ctrl+K closes the phone's drawer it was in -, or
// disabled), or it is the page body - nothing had the focus when the dialog
// opened (A56-9: Ctrl+K as the page loads; a tap on iOS Safari): then to the
// view on show - its first heading, else the view itself (App's <main>) -
// never to the page body. After a pointer's press (`byPointer` - a toast's
// Dismiss or Undo clicked, A56b-5, as the portal's N1750) the page does not
// move under it: back without scrolling - and, that gone or never there, the
// view's heading without scrolling: never the page body either (A56c-3,
// N1948 - a screen reader's press taken for a pointer's lost its place there).
export function focusBack(to, { byPointer = false } = {}) {
  if (to && to !== document.body && to.isConnected && typeof to.focus === "function") {
    if (byPointer) to.focus({ preventScroll: true });
    else to.focus();
    if (document.activeElement === to) return;
  }
  const view = document.querySelector("main");
  const target = view?.querySelector("h1, h2") || view;
  if (!target) return;
  if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
  if (byPointer) target.focus({ preventScroll: true });
  else target.focus();
}
