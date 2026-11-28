// The console's light / dark theme (Phase 8, S5; N707). It follows the system's setting until the person chooses
// (the switch "Dark mode"), also when the system changes while the page is open; where nothing is known it is
// dark. The choice - not personal, not a secret - is kept in this browser as `phish_console_theme`, "light" or
// "dark"; a stored value of another shape counts as none and is removed (E2b's rule). The page's attribute
// `data-theme` picks the palette (styles.css). public/theme-boot.js sets it before the first paint with the same
// rules; this module keeps it right while the page runs.
export const THEME_KEY = "phish_console_theme";
export const THEME_EVENT = "phish-theme";        // said on the window when the theme on show changes
const THEMES = ["light", "dark"];
const LIGHT = "(prefers-color-scheme: light)";

export function chosenTheme() {
  try {
    const value = localStorage.getItem(THEME_KEY);
    if (THEMES.includes(value)) return value;
    if (value !== null) localStorage.removeItem(THEME_KEY);
  } catch { /* storage unavailable: nothing chosen */ }
  return null;
}

function systemQuery() {
  try { return window.matchMedia(LIGHT); } catch { return null; }
}

// a choice storage could not keep holds for this page - kept on the page itself, read after storage and before the
// system (FR1, RR7: the next system change or storage event turned it back)
const CHOSEN_HERE = "data-theme-chosen";
function chosenHere() {
  const theme = document.documentElement.getAttribute(CHOSEN_HERE);
  return theme === "light" || theme === "dark" ? theme : null;
}

export const currentTheme = () => chosenTheme() || chosenHere() || (systemQuery()?.matches ? "light" : "dark");

export function showTheme() {
  const theme = currentTheme();
  if (document.documentElement.getAttribute("data-theme") === theme) return;
  document.documentElement.setAttribute("data-theme", theme);
  window.dispatchEvent(new Event(THEME_EVENT));
}

// the switch: this browser's choice from now on
export function chooseTheme(theme) {
  try {
    localStorage.setItem(THEME_KEY, theme);
    document.documentElement.removeAttribute(CHOSEN_HERE);
  } catch {
    document.documentElement.setAttribute(CHOSEN_HERE, theme);        // storage unavailable: this page only
  }
  document.documentElement.setAttribute("data-theme", theme);
  window.dispatchEvent(new Event(THEME_EVENT));
}

// While the page runs: a change of the system's setting (heard only while nothing is chosen - showTheme asks
// chosenTheme first) and a choice made in another tab of this browser. Returns the way to stop listening.
export function followTheme() {
  const query = systemQuery();
  const onSystem = () => showTheme();
  const onStorage = (e) => { if (e.key === THEME_KEY || e.key === null) showTheme(); };
  query?.addEventListener?.("change", onSystem);
  window.addEventListener("storage", onStorage);
  return () => {
    query?.removeEventListener?.("change", onSystem);
    window.removeEventListener("storage", onStorage);
  };
}
