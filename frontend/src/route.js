// The console's address (Phase 8, R1 - hand-written, no router package): `#/<view>` and that view's settings, as
// `#/people?band=High&sort=name&dir=asc` or `#/manage?org=<id>&tab=users`. Read and written here alone.
// - The views are App.jsx's PAGES - To review and Account too (the manager's N714, G8). An unknown view is the
//   Overview; a bare `#`, an empty address and an account link's `#link=` are no route (link.js reads a link first).
// - VIEWS and SETTINGS are COPIES - of App.jsx's PAGES, People's columns and bands (People.jsx COLS, shared.jsx BANDS),
//   the Trends ranges (Trends.jsx RANGES) and Manage's tabs: exported for routeLists.test.js, which reads each list
//   where it lives and holds the copies equal, both ways (R-12).
// - Each setting is kept only when its value is one its view knows; any other value, and a setting the view does not
//   have, is dropped - his route.js took any section and any value as they came.
// - `org`: the organisation a super administrator has open - its id, never its name (App checks it against the list).
// - Never in the address: an account link's token, a name, an email, People's search text (N714, G9: it may hold a
//   name or an email). So People's free words - a department, a seniority - are short, with no "@" and no control
//   character, read or written.
// Phase 9c (S4): the calculation, the simulations and the AI provider; the calculation's `person` - an id, as `org`
export const VIEWS = ["overview", "people", "trends", "calculation", "simulations", "manage", "organisations",
                      "aiprovider", "review", "account"];
const ID = /^[A-Za-z0-9-]{1,64}$/;
// eslint-disable-next-line no-control-regex
const WORD = /^[^\u0000-\u001f\u007f@]{1,80}$/;
export const SETTINGS = {
  people: { dept: WORD, band: ["Low", "Moderate", "High", "Critical"], role: WORD,
            sort: ["name", "department", "seniority", "hrs", "band", "susceptibility", "org_risk", "campaigns"],
            dir: ["asc", "desc"] },
  trends: { weeks: ["8", "12", "26"] },
  calculation: { person: ID },
  manage: { tab: ["campaigns", "roster", "users", "integration", "settings"] },
};
const knows = (rule, value) => typeof value === "string" && (Array.isArray(rule) ? rule.includes(value) : rule.test(value));

// {view, org, settings} - or null when the address holds no route
export function readRoute(hash) {
  if (typeof hash !== "string" || !hash.startsWith("#/")) return null;
  const rest = hash.slice(2);
  const at = rest.indexOf("?");
  const path = at === -1 ? rest : rest.slice(0, at);
  const found = new URLSearchParams(at === -1 ? "" : rest.slice(at + 1));
  const view = VIEWS.includes(path) ? path : "overview";
  const settings = {};
  for (const [key, rule] of Object.entries(SETTINGS[view] || {})) {
    if (knows(rule, found.get(key))) settings[key] = found.get(key);
  }
  return { view, org: knows(ID, found.get("org")) ? found.get("org") : null, settings };
}

// a view's settings read from anything else - a saved view (F3): only the fields the view knows, each a value it
// knows, its type too
export function settingsOf(view, from) {
  const out = {};
  for (const [key, rule] of Object.entries(SETTINGS[view] || {})) {
    if (knows(rule, from?.[key])) out[key] = from[key];
  }
  return out;
}

// The mark of the account an entry of the tab's history was written for (N1562): kept in the entry's own state - never
// in the address - and no address in it: a hash of the account's address (FNV-1a, 32 bits), the same for the same
// account at every sign-in, so its own entries stay its own across a sign-out and a reload (N1128)
export function accountMark(email) {
  let h = 0x811c9dc5;
  for (const ch of String(email).toLowerCase()) {
    h ^= ch.codePointAt(0);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return `m${h.toString(36)}`;
}

// the address of a route: the organisation first, then the view's settings in a fixed order
export function routeHash({ view, org = null, settings = {} }) {
  const known = VIEWS.includes(view) ? view : "overview";
  const query = new URLSearchParams();
  if (knows(ID, org)) query.set("org", org);
  for (const [key, rule] of Object.entries(SETTINGS[known] || {})) {
    if (knows(rule, settings[key])) query.set(key, settings[key]);
  }
  const written = query.toString();
  return `#/${known}${written ? `?${written}` : ""}`;
}
