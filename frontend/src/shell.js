// The console's shell (Phase 8, S8 and S9): the sidebar that folds to a rail, and on a phone the drawer behind
// "Menu" - their state, the window's widths they follow, the drawer's focus and keys. Out of App.jsx's Console, where
// it was about 190 lines of its own (the code review's RC8, before routes are added there).
import { useEffect, useRef, useState } from "react";

// The sidebar folds to a 76 px rail (Phase 8, S8; N708). The choice - not personal - is kept in this browser as
// "1" (folded) or "0"; another stored value counts as none and is removed (E2b's rule). With no choice, a window
// 1080 px wide or narrower starts folded and the rail follows the width.
const NAV_KEY = "phish_nav_collapsed";
const NARROW = "(max-width: 1080px)";
const PHONE = "(max-width: 760px)";        // the sidebar becomes a drawer behind "Menu" (S9)
const TAB_STOPS = 'button:not([disabled]), a[href], select:not([disabled]), input:not([disabled]), [tabindex="0"]';
function navChoice() {
  try {
    const value = localStorage.getItem(NAV_KEY);
    if (value === "1" || value === "0") return value === "1";
    if (value !== null) localStorage.removeItem(NAV_KEY);
  } catch { /* storage unavailable: nothing chosen */ }
  return null;
}
function mediaQuery(query) {
  try { return window.matchMedia(query); } catch { return null; }
}
// A stop the drawer's Tab round may use: really drawn - neither it nor anything holding it, up to `within`, is
// display: none or visibility: hidden (S9b: the phone rule hides the fold button, which must not be the round's
// first stop - the focus would stay where it was, or leave the drawer).
function drawn(el, within) {
  for (let node = el; node && node !== within; node = node.parentElement) {
    const style = window.getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden") return false;
  }
  return true;
}

// A media query's answer, followed while the page is open; `onChange(matches)` is told of each change too.
export function useMedia(query, onChange) {
  const [matches, setMatches] = useState(() => !!mediaQuery(query)?.matches);
  const told = useRef(onChange);
  told.current = onChange;
  useEffect(() => {
    const list = mediaQuery(query);
    const follow = (e) => {
      setMatches(!!e.matches);
      told.current?.(!!e.matches);
    };
    list?.addEventListener?.("change", follow);
    return () => list?.removeEventListener?.("change", follow);
  }, [query]);
  return matches;
}

export function useShell() {
  // the rail: folded by the person's choice, else by the window's width (S8)
  const [navChosen, setNavChosen] = useState(navChoice);
  const narrow = useMedia(NARROW);
  // the phone drawer (S9): open only on a phone's width - a wider window closes it
  const [navOpen, setNavOpen] = useState(false);
  const phone = useMedia(PHONE, (matches) => { if (!matches) setNavOpen(false); });
  const drawerOpen = navOpen && phone;
  const sidebar = useRef(null);
  const menuButton = useRef(null);
  const drawerWasOpen = useRef(false);
  const movedOn = useRef(false);      // closed by a move to a view: the focus goes to its name, not to Menu
  useEffect(() => {
    if (drawerOpen) {
      drawerWasOpen.current = true;
      // the current section - Account too, which is no tab (FR1, RA3's minor point)
      (sidebar.current?.querySelector('[aria-current="page"]') || sidebar.current?.querySelector(".tab"))?.focus();
    } else if (drawerWasOpen.current) {
      drawerWasOpen.current = false;
      if (!movedOn.current) menuButton.current?.focus();
      movedOn.current = false;
    }
  }, [drawerOpen]);
  // inside the open drawer: Escape closes it, Tab and Shift+Tab go round inside it
  function drawerKeys(e) {
    if (!drawerOpen) return;
    if (e.key === "Escape") {
      e.preventDefault();
      setNavOpen(false);
      return;
    }
    if (e.key !== "Tab") return;
    const stops = [...sidebar.current.querySelectorAll(TAB_STOPS)].filter((el) => drawn(el, sidebar.current));
    const [first, last] = [stops[0], stops[stops.length - 1]];
    if (e.shiftKey ? document.activeElement === first : document.activeElement === last) {
      e.preventDefault();
      (e.shiftKey ? last : first)?.focus();
    }
  }
  const folded = navChosen ?? narrow;
  // folded, the rail shows icons only: a mouse user hears each button's words as a tooltip, its own name (FB1, the
  // browser look's question a); open - or a phone's drawer, which shows the words - no tooltip repeats them
  const tips = folded && !phone;
  const foldWords = folded ? "Expand sidebar" : "Collapse sidebar";
  function toggleNav() {
    setNavChosen(!folded);
    try { localStorage.setItem(NAV_KEY, folded ? "0" : "1"); } catch { /* storage unavailable: this page only */ }
  }
  return { phone, drawerOpen, setNavOpen, sidebar, menuButton, movedOn, drawerKeys, folded, tips, foldWords,
           toggleNav };
}
