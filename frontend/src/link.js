// Account links arrive as CONSOLE_URL/#link=<token> (first-run setup, an
// invitation, a password reset - one-time and expiring, backend links.py).
// The token is read ONCE, when the app starts, and removed from the address
// bar and from the current history entry at once (replaceState adds no
// entry), so it is not left for the Back button, the next person at this
// browser or a screenshot. It is read here, at module level via main.jsx -
// not in a component: React StrictMode runs state initialisers twice.
const LINK_PREFIX = "#link=";
const TOKEN = /^[A-Za-z0-9_-]{1,256}$/;

// The token; "" for a damaged link (the page then says it cannot be used);
// null when the address holds no link.
export function takeLinkToken() {
  const { hash, pathname, search } = window.location;
  if (!hash.startsWith(LINK_PREFIX)) return null;
  window.history.replaceState(window.history.state, "", pathname + search);
  const token = hash.slice(LINK_PREFIX.length);
  return TOKEN.test(token) ? token : "";
}
