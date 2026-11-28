/* The page's theme, set before its first paint (Phase 8, item 4 - N707): dark or light as the system says -
   following the system while the page is open - until the person chooses; then their choice, kept in this
   browser for the next visit. This is the only code of the page that touches localStorage (window.PortalPrefs):
   one key per setting, each holding one of its few values - a value of another shape counts as none and is
   removed. Nothing of an account is ever kept. */
(() => {
  const THEME = 'portal_theme';
  const SHAPES = { [THEME]: ['dark', 'light'] };
  // the browser's own bar takes the page's colour - the palettes' --bg (styles.css)
  const PAGE = { dark: '#080d12', light: '#f1f3f4' };
  const root = document.documentElement;
  let system = null;
  try { system = window.matchMedia('(prefers-color-scheme: light)'); } catch (e) { system = null; }
  // a choice made here while the browser keeps nothing (its storage blocked): this page's only
  let chosenHere = null;

  // A kept value of its key's shape, or null - anything else counts as none and is removed.
  function get(key) {
    let value = null;
    try { value = window.localStorage.getItem(key); } catch (e) { return null; }
    if (value === null || (SHAPES[key] || []).includes(value)) return value;
    try { window.localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
    return null;
  }
  // Keeps a value of its key's shape; false when it is none, or when the browser keeps nothing.
  function set(key, value) {
    if (!(SHAPES[key] || []).includes(value)) return false;
    try { window.localStorage.setItem(key, value); return true; } catch (e) { return false; }
  }
  const chosen = () => chosenHere || get(THEME);
  const theme = () => chosen() || (system && system.matches ? 'light' : 'dark');
  const heard = [];
  function apply() {
    const now = theme();
    root.setAttribute('data-theme', now);
    const bar = document.querySelector('meta[name="theme-color"]');
    if (bar) bar.setAttribute('content', PAGE[now]);
    for (const fn of heard) fn(now);
  }
  // The person's choice: shown at once, kept for the next visit (this page's only, when nothing can be kept).
  function choose(next) {
    if (!SHAPES[THEME].includes(next)) return;
    chosenHere = set(THEME, next) ? null : next;
    apply();
  }
  apply();
  // the system's setting changes while nothing is chosen: the page follows at once
  if (system) {
    const follow = () => { if (!chosen()) apply(); };
    if (system.addEventListener) system.addEventListener('change', follow);
    else if (system.addListener) system.addListener(follow);
  }
  window.PortalPrefs = { theme: () => root.getAttribute('data-theme'), chosen, choose, get, set,
                         onTheme: (fn) => { heard.push(fn); } };
})();
