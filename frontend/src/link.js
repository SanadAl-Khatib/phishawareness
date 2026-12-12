// Account links arrive as CONSOLE_URL/#link=<token> (first-run setup, an
// invitation, a password reset - one-time and expiring, backend links.py).
// The token is taken when the app starts (main.jsx, at module level - React
// StrictMode runs state initialisers twice) and when a link is pasted into an
// open console tab (App's hashchange listener), and removed at once from the
// address bar and the current history entry (replaceState adds no entry): it
// is not left for the Back button or a screenshot. It CANNOT be removed from
// the browser's own history list / address-bar suggestions, which recorded
// the URL as it was opened - so open account links on your own device
// (Phase 11 docs; review FX14).
const LINK_PREFIX = "#link=";
const TOKEN = /^[A-Za-z0-9_-]{1,256}$/;

// The address holds a link (Phase 8, N2409 - a page left for good leaves it there and loads afresh: main.jsx takes it).
export const linkInAddress = () => window.location.hash.startsWith(LINK_PREFIX);

// The token; "" for a damaged link (the page then says it cannot be used);
// null when the address holds no link.
export function takeLinkToken() {
  const { hash, pathname, search } = window.location;
  if (!hash.startsWith(LINK_PREFIX)) return null;
  window.history.replaceState(window.history.state, "", pathname + search);
  const token = hash.slice(LINK_PREFIX.length);
  return TOKEN.test(token) ? token : "";
}
