// The portal's single-page app under test (Phase 6a-2 review round, D54): the
// REAL index.html body and the page's scripts run in the test's jsdom; only the
// outermost I/O is replaced - fetch (a table of answers, like the console's
// src/test/server.js) and the timers / clock (vi.useFakeTimers in the tests).
// jsdom has no <dialog> behaviour, so showModal / close / Escape are modelled
// here the way a browser runs them.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");     // run from frontend/
const read = (name) => readFileSync(join(STATIC, name), "utf-8");
const INDEX = read("index.html");
const PAGE = INDEX.match(/<body>([\s\S]*)<\/body>/)[1];
const BODY = PAGE.replace(/<script[^>]*><\/script>/g, "");
// <head>: its scripts run before the body exists, as in the browser - js/theme.js sets the theme before the
// first paint (Phase 8, item 4) - and its other tags (the metas the theme sets) are put in place first.
const HEAD = INDEX.match(/<head>([\s\S]*)<\/head>/)[1];
export const HEAD_SCRIPTS = [...HEAD.matchAll(/<script src="\/([^"]+)"><\/script>/g)].map((m) => m[1]);
const HEAD_JS = HEAD_SCRIPTS.map(read).join("");
const HEAD_TAGS = HEAD.replace(/<script[^>]*><\/script>/g, "");
// The page's code: the scripts index.html's body loads, in its order - one global scope, as in the browser
// (Phase 8, item 12: app.js was split into ordered plain files). SOURCE is that code, for the tests that
// read it as text.
export const SCRIPTS = [...PAGE.matchAll(/<script src="\/([^"]+)"><\/script>/g)].map((m) => m[1]);
export const SOURCE = SCRIPTS.map(read).join("");
const APP_JS = SOURCE;
// the style sheet the page links (Phase 8, item 1b: a new address, so no old cached copy meets the new page)
export const CSS = read(INDEX.match(/<link rel="stylesheet" href="\/([^"]+)">/)[1]);

export const MIN = 60_000;
export const NETWORK = Symbol("no answer");     // fetch itself fails (offline)

// <dialog>: open / showModal / close and the close event; Escape = a keydown
// at the focused element, then (unless the page cancelled that keydown) a
// cancelable "cancel", then close unless the page prevented it.
function dialogs() {
  const P = window.HTMLDialogElement.prototype;
  if (P.showModal) return;
  if (!Object.getOwnPropertyDescriptor(P, "open")) {
    Object.defineProperty(P, "open", {
      configurable: true,
      get() { return this.hasAttribute("open"); },
      set(v) { if (v) this.setAttribute("open", ""); else this.removeAttribute("open"); },
    });
  }
  P.showModal = function showModal() {
    if (this.open) throw new DOMException("The dialog is already open.", "InvalidStateError");
    this.setAttribute("open", "");
  };
  P.close = function close() {
    if (!this.open) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}
// `held: false` - an Escape the page cannot hold through "cancel" (Chrome's
// close watcher, pressed again without a click between): the dialog closes
// anyway. A keydown the page cancels is no close request at all (the HTML
// close request steps) - how a page holds Escape however often it comes.
export function pressEscape({ held = true } = {}) {
  const d = document.querySelector("dialog[open]");
  if (!d) return false;
  const key = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  (document.activeElement || document.body).dispatchEvent(key);
  if (key.defaultPrevented) return true;
  const ev = new Event("cancel", { cancelable: held });
  d.dispatchEvent(ev);
  if (!ev.defaultPrevented) d.close();
  return true;
}

// A fake portal server. Keys are "METHOD /path"; a value is an answer
// {status, body, headers} (or a `file`, a Blob: a document to save), NETWORK, a list used in turn (the last one
// repeats) or a function (request) -> answer (may be async - hold a request
// open with deferred()). A request no route answers is recorded in
// `unexpected` (the tests' afterEach fails on it) and answered 599.
export function portalServer(routes = {}) {
  const table = Object.fromEntries(
    Object.entries(routes).map(([k, v]) => [k, Array.isArray(v) ? [...v] : v]));
  const requests = [];
  const unexpected = [];
  const fetch = vi.fn(async (url, opts = {}) => {
    const method = (opts.method || "GET").toUpperCase();
    const where = new URL(String(url), location.href);
    const path = where.pathname;
    const key = `${method} ${path}`;                // the query string is not part of the key
    const request = { key, method, path, query: where.searchParams, headers: { ...(opts.headers || {}) },
                      credentials: opts.credentials, body: opts.body,
                      json: () => JSON.parse(opts.body) };
    requests.push(request);
    let answer = table[key];
    if (answer === undefined) {
      unexpected.push(key);
      answer = { status: 599, body: { detail: `unexpected request ${key}` } };
    }
    if (Array.isArray(answer)) answer = answer.length > 1 ? answer.shift() : answer[0];
    if (typeof answer === "function") answer = await answer(request);
    if (answer === NETWORK) throw new TypeError("Failed to fetch");
    return reply(answer);
  });
  vi.stubGlobal("fetch", fetch);
  return {
    requests, unexpected,
    on(key, answer) { table[key] = Array.isArray(answer) ? [...answer] : answer; },
    sent(key) { return requests.filter((r) => r.key === key); },
  };
}
function reply({ status = 200, body = {}, headers = {}, file = null } = {}) {
  const text = status === 204 ? "" : JSON.stringify(body);
  return { ok: status >= 200 && status < 300, status, headers: new Headers(headers),
           text: async () => text, blob: async () => file };
}
// The check of an authenticator's code (both apps' mfa.py _use_step): each
// code's time step is taken once, and never an earlier one after a later - a
// code that is not taken is a miss on the account's lock. Here a code IS its
// time step ("100" before "101").
export function authenticator() {
  const app = { last: -1, misses: 0 };
  app.take = (code) => {
    const step = Number(code);
    if (step <= app.last) {
      app.misses += 1;
      return false;
    }
    app.last = step;
    return true;
  };
  return app;
}
export function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

// The server's answer to GET .../auth/session (or a keepalive): the idle and
// the 8-hour end fixed `idleMin` / `untilMin` from now (the fake clock), and
// the server's `now` read at each answer, as the real one does. `skewMin`:
// the server's clock is that far ahead of the browser's.
export function session({ id = "u1", email = "ann@example.test", idleMin = 30, untilMin = 8 * 60,
                          role, tenant_id, skewMin = 0 } = {}) {
  const skew = skewMin * MIN;
  const start = Date.now() + skew;
  const at = (ms) => new Date(ms).toISOString();
  return () => {
    const body = { id, email, signed_in_until: at(start + untilMin * MIN),
                   idle_until: at(start + idleMin * MIN), now: at(Date.now() + skew) };
    if (role !== undefined) Object.assign(body, { role, tenant_id: tenant_id ?? null });
    return { body };
  };
}
// What the employee dashboard loads once signed in.
export function employeePages(me = {}) {
  return {
    "GET /api/portal/me": { body: { id: "u1", email: "ann@example.test", status: "active", outstanding_count: 0,
                                    unacked_policies: 0, needs_inperson: false,
                                    risk: { band: "Low", hrs: 10 }, ...me } },
    "GET /api/portal/assignments": { body: [] },
    "GET /api/portal/policies": { body: [] },
  };
}
export const signedOut = (code = "signed_out", detail = "You are signed out. Sign in to continue.",
                          where = undefined) => ({ status: 401, body: { detail, code, ...(where ? { where } : {}) } });

// The browser's media settings (jsdom has none): matchMedia's answers for the system's light / dark setting
// (Phase 8, item 4) and for a screen 1080 px wide or narrower (item 7). `system.change(light)`,
// `screen.change(narrow)` - the person changes them while the page is open.
export let system = null;
export let screen = null;
export let phone = null;               // 760 px or narrower: the rail is a drawer (item 8) - `phone.change(narrow)`
function setting(media, matches) {
  const heard = [];
  const it = {
    matches, media,
    addEventListener(type, fn) { if (type === "change") heard.push(fn); },
    removeEventListener(type, fn) { const at = heard.indexOf(fn); if (at >= 0) heard.splice(at, 1); },
    change(now) { it.matches = now; for (const fn of [...heard]) fn({ matches: now, media }); },
  };
  return it;
}
function mediaSettings(light, narrow, small) {
  system = setting("(prefers-color-scheme: light)", light);
  screen = setting("(max-width: 1080px)", narrow || small);
  phone = setting("(max-width: 760px)", small);
  const known = [system, screen, phone];
  window.matchMedia = (query) => known.find((it) => it.media === query)
    || { matches: false, media: query, addEventListener() {}, removeEventListener() {} };
}

// Load the page: its <head> first (the theme: the system's setting `prefersLight`, or the choice this browser
// keeps), a fresh body, the cookies given, then its scripts as the browser runs them (their own consts, the
// listeners they add - removed again by unloadPortal, so one test's page never answers the next one's clicks).
// `sameTab`: a reload in the same tab - the tab's sessionStorage stays (N654's marker), and so does the browser's
// localStorage (the theme chosen); a new load, a new tab or the next test starts without them.
let added = [];
export function loadPortal({ cookies = { portal_csrf: "csrf-emp", portal_admin_csrf: "csrf-adm" }, sameTab = false,
                             prefersLight = false, narrow = false, phone: small = false } = {}) {
  unloadPortal({ sameTab });
  dialogs();
  mediaSettings(prefersLight, narrow, small);
  document.head.innerHTML = HEAD_TAGS;
  new Function(HEAD_JS)();
  document.body.innerHTML = BODY;
  for (const [k, v] of Object.entries(cookies)) document.cookie = `${k}=${v}; path=/`;
  const targets = [document, window];
  const before = targets.map((t) => Object.getOwnPropertyDescriptor(t, "addEventListener"));
  for (const t of targets) {
    const own = t.addEventListener;
    t.addEventListener = function addEventListener(type, fn, opts) {
      added.push([t, type, fn, opts]);
      return own.call(this, type, fn, opts);
    };
  }
  let page;
  try {
    page = new Function(`${APP_JS}\nreturn { App, Emp, Adm, NONCE };`)();
  } finally {
    targets.forEach((t, i) => {
      if (before[i]) Object.defineProperty(t, "addEventListener", before[i]);
      else delete t.addEventListener;
    });
  }
  return page;
}
export function unloadPortal({ sameTab = false } = {}) {
  for (const [t, type, fn, opts] of added) t.removeEventListener(type, fn, opts);
  added = [];
  document.body.innerHTML = "";
  document.head.innerHTML = "";
  document.title = "";
  if (!sameTab) {
    sessionStorage.clear();
    localStorage.removeItem("portal_theme");
    localStorage.removeItem("portal_nav_collapsed");
  }
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-fold");
  document.documentElement.removeAttribute("data-away");    // a page left covered (G1) is not the next test's
  delete window.PortalPrefs;
  delete window.matchMedia;
  system = null;
  screen = null;
  phone = null;
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0].trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
}

// Time passes (fake timers): timers run and the promises they start settle.
export async function wait(ms = 0) {
  await vi.advanceTimersByTimeAsync(ms);
}
// A live region's text once the 100 ms say() delay is over.
export const region = (id) => document.getElementById(id).textContent;
// The first toast said since the tab last moved on (an account leaving or entering) says how to reach its Dismiss,
// after its words (A56-2, N1959): what the toasts' region (#toast) holds for it.
export const F8_SAID = "Press F8 to reach Dismiss.";
export const withF8 = (words) => `${words} ${F8_SAID}`;
export const dialog = () => document.getElementById("still");
export const shown = (el) => !!el && !el.classList.contains("hidden");
export function click(el) {
  if (!el) throw new Error("nothing to click");
  el.click();
}
export const button = (text, root = document) => [...root.querySelectorAll("button")]
  .find((b) => b.textContent.trim() === text);
// A finder's buttons (Phase 8, item 5b): those of `root` - and when it is the page (#view), the rail's pages too,
// after the page's own. The pages left the page for the rail's navigation; no page's name also names a button of
// the page (rail-pages.test.js pins it), so a finder by name still finds one button.
export function buttonsIn(root = document) {
  const own = [...root.querySelectorAll("button")];
  return root.id === "view" ? [...own, ...document.getElementById("sideNav").querySelectorAll("button")] : own;
}
