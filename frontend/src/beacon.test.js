// Phase 9c, chat 67 (the build plan's stage 0c, item B0; TR-06, BD-14): the first test of instrumentation/beacon.js,
// the script a simulation's landing page loads. It pinned what the script did as 19 December's real run saw it (the
// build plan's section 4: "clicked" at load, "field_focus" on the password field, the stay and "typed_no_submit" once,
// when the page was first left). Chat 69 (R-d, R6 - decision 21 (1)) changed the script test-first here: the stay is
// sent when it first passes 10 s (the engine's DWELL_THRESHOLD_SECONDS) and again at every hide, never beyond the
// beacon's own limits (0 to 86,400 s); the typing at every hide unless the form was sent; the click and the field
// focus once - so a tab switch to the console no longer loses the stay or the typing (design calls N3392-N3396).
// Chat 70 (R-d2 - the fifth adversarial check's rd-1; the manager's call N3324): the stay is the time the page is
// SHOWN - counted from the start if it is shown, paused at each hide, resumed at each show (the back-forward cache
// too); a page loaded hidden counts from its first show - and its 10 s report comes when the shown time first passes
// 10 s, its timer armed at each show for the rest and cleared at each hide: a tab left open in the background adds
// nothing (design calls N3441-N3445).
// Chat 71 (R-g - the sixth adversarial check's rd2-1): the time shown is read on performance.now(), which only goes
// forward, never on Date.now(): the computer's clock set forward or back while the page is open - a time sync, by hand -
// adds nothing to the stay and takes nothing away. A browser without performance.now() keeps Date.now() and R-d2's rule
// for a clock set back, whose pins now open such a page (clock: "wall") (design calls N3515, N3516). F-b (the ninth
// check's bj-1): a performance.now() that reads a little less than the timers' clock when the 10 s timer fires - Firefox
// rounds it so in about one timer of twenty - is played by the page's `behind`.
//
// Each test opens a landing page of its own: a new jsdom window at the page's address, the beacon's settings in
// window.PHISH_BEACON, then the file's text run in that window, as a browser runs a page's script - not in the console
// test's own window, where the console's modules listen (api.js adds a visibilitychange listener at import, and
// src/test/setup.js imports api.js) and the beacon's listeners and once-flags would outlive the test (design call
// N3140). Only the page's outermost I/O is replaced: navigator.sendBeacon and fetch (jsdom has neither; on every page
// both are the test's own, so nothing is ever sent), the page's clocks - its Date.now, its performance.now, and its
// timers' own clock with setTimeout and clearTimeout, whose timers run only as the test lets time pass (N3397) - and its
// visibility (jsdom keeps "prerender") (N3141). Every read of a field's value, and of the character a key or input event carries, made
// by the script's own code is counted (jsdom's selector engine reads each key event's `key` itself): after each test
// there must have been none, and nothing written to the page's console or thrown into it (N3143). Some pins go past
// the brief's list (N3142).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { JSDOM, VirtualConsole } from "jsdom";
import { afterEach, describe, expect, test } from "vitest";

const read = (...path) => readFileSync(join(process.cwd(), "..", ...path), "utf-8");      // run from frontend/
const BEACON = read("instrumentation", "beacon.js");
const SOURCE = "instrumentation/beacon.js";            // the script's name in a stack trace (the sourceURL it runs as)
const PASSES = 10_500;     // ms from the script's start: the first stay above 10 s as sent - Math.round(10.5) = 11
const CAP = 86_400;        // the beacon's own limit of a stay, in seconds (backend beacon.py: BeaconEvent.seconds)

const ENDPOINT = "http://127.0.0.1:8000/api/v1/integrations/beacon/events";
const TENANT = "6e1d2f3a-4b5c-4d6e-8f70-819203a4b5c6";
const TOKEN = "made-up-beacon-token";
const RID = "q7RzK2w";                                 // a rid as GoPhish makes them: seven random characters
const SETTINGS = { endpoint: ENDPOINT, tenantId: TENANT, token: TOKEN };
const AT = `${ENDPOINT}?tenant_id=${TENANT}`;          // where every request goes (this tenant id needs no escaping)
const T0 = Date.UTC(2026, 11, 19, 8, 20);              // the wall clock when the script starts
const OPENED = 812.25;                                 // and performance.now() then: ms since the page began to open
const FETCH = { method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true, mode: "cors" };

// The form of example_landing.html - the work email (filled as the user name) and the password, neither named - and,
// beside it, fields that are no credential: a search box and a comment box (N3144).
const PAGE = `<form id="f" method="post">
  <input id="email" type="email" autocomplete="username">
  <input id="password" type="password" autocomplete="current-password">
  <button id="go" type="submit">Sign in</button>
</form>
<input id="q" type="search" name="q">
<textarea id="note"></textarea>`;

// A request as it should be: by sendBeacon (a Blob of JSON) or by fetch, to AT, carrying {token, rid, events}.
const queued = (events, { rid = RID, token = TOKEN, url = AT } = {}) =>
  ({ via: "sendBeacon", url, blob: "application/json", payload: { token, rid, events } });
const fetched = (events, { rid = RID, token = TOKEN, url = AT } = {}) =>
  ({ via: "fetch", url, init: FETCH, payload: { token, rid, events } });
const CLICKED = [{ type: "clicked" }];
const FOCUS = [{ type: "field_focus" }];
const stay = (seconds, typed = false) => [{ type: "dwell", seconds }, ...(typed ? [{ type: "typed_no_submit" }] : [])];

const CONSOLE = ["assert", "clear", "count", "countReset", "debug", "dir", "dirxml", "error", "group",
                 "groupCollapsed", "groupEnd", "info", "log", "table", "time", "timeEnd", "timeLog", "trace", "warn"];
const KEY_FACTS = ["key", "code", "keyCode", "charCode", "which"];

// Is the script's own code asking? (Its frames carry SOURCE; a read by jsdom or by this test carries none.)
function byScript() {
  const limit = Error.stackTraceLimit;
  Error.stackTraceLimit = Infinity;
  try {
    return new Error().stack.includes(`${SOURCE}:`);
  } finally {
    Error.stackTraceLimit = limit;
  }
}

const pages = [];
afterEach(() => {
  const left = pages.splice(0);
  for (const page of left) page.window.close();
  for (const page of left) {
    expect(page.reads, "what was typed, read by the script").toEqual([]);
    expect(page.said, "the page's console: written to, or an error thrown into the page").toEqual([]);
  }
});

// The landing page at 127.0.0.1:8000/sim/l<query>, the script run at one moment of the page's loading (`at`):
// "loading" - a plain <script> in the head, while the page is still being read; "interactive" - a defer script (the
// README's snippet): the page read, DOMContentLoaded not yet fired; "complete" - after the page's load event.
// `reading`: for a script run while the page loads, the time from its start until the page has been read (jsdom
// fires DOMContentLoaded from promises, so in the microtasks of the test's own `await` - before its next line).
// `settings`: window.PHISH_BEACON (null: the page sets none). `beacon`: what navigator.sendBeacon does - "queues"
// (answers true), "full" (answers false: it could not queue the data), "throws", or "none" (the browser has none).
// `fetchThrows`: fetch itself throws. `shown`: the page visible when the script runs (false: a tab opened in the
// background - hidden until the test shows it). `clock`: what the browser tells the time shown by - "steady" (it has
// performance.now), "wall" (its performance has no now) or "bare" (it has no performance at all).
async function landing({ query = `?rid=${RID}`, settings = SETTINGS, at = "interactive", reading = 0,
                         beacon = "queues", fetchThrows = false, body = PAGE, shown = true, clock = "steady" } = {}) {
  const page = { reads: [], said: [], listens: [], requests: [], armed: [], shows: [], wallReads: 0, sentAtRun: null,
                 sentBeforeContentLoaded: null };
  const out = Object.fromEntries(CONSOLE.map((name) => [name, (...args) => page.said.push([name, ...args.map(String)])]));
  const dom = new JSDOM(`<!DOCTYPE html><html lang="en"><head><title>Sign in</title></head><body>${body}</body></html>`,
    { url: `http://127.0.0.1:8000/sim/l${query}`, runScripts: "outside-only",
      virtualConsole: new VirtualConsole().forwardTo(out) });
  const w = dom.window;
  page.window = w;
  pages.push(page);
  w.addEventListener("pageshow", (event) => page.shows.push(event.persisted));

  // The page's two clocks (N3397): its Date.now - a wall clock, which can be set back or forward - and the one that
  // only goes forward, its performance.now's (OPENED when the script starts) and its timers'. A timer the script arms
  // runs when the test lets its time pass (wait), at its own moment, both clocks then there; `late` moves both clocks
  // and holds the timers back, as a hidden tab's throttled timers run late - they run at the next wait.
  let now = T0;
  let mono = 0;
  let behind = 0;                         // ms that performance.now reads less than the timers' clock, from now on
  w.Date.now = () => { page.wallReads += 1; return now; };
  const steady = { now() {
    if (this !== steady) throw new w.TypeError("Illegal invocation");       // as a browser's, called on its own
    return OPENED + mono - behind;
  } };
  Object.defineProperty(w, "performance",
                        { configurable: true, value: { steady, wall: {}, bare: undefined }[clock] });
  const timers = [];
  let armed = 0;
  w.setTimeout = (fn, ms, ...args) => {
    armed += 1;
    timers.push({ id: armed, due: mono + Math.max(0, Number(ms) || 0), fn, args });
    page.armed.push(ms);
    return armed;
  };
  w.clearTimeout = (id) => {
    const at = timers.findIndex((timer) => timer.id === id);
    if (at >= 0) timers.splice(at, 1);
  };
  const pass = (ms) => { now += ms; mono += ms; };
  const runUntil = (until) => {
    for (;;) {
      const [next] = timers.filter((timer) => timer.due <= until).sort((a, b) => a.due - b.due || a.id - b.id);
      if (!next) break;
      timers.splice(timers.indexOf(next), 1);
      pass(Math.max(0, next.due - mono));
      next.fn(...next.args);
    }
    pass(until - mono);
  };
  let visibility = shown ? "visible" : "hidden";
  Object.defineProperty(w.document, "visibilityState", { configurable: true, get: () => visibility });
  Object.defineProperty(w.document, "hidden", { configurable: true, get: () => visibility === "hidden" });
  const sendBeacon = (url, data) => {
    page.requests.push({ via: "sendBeacon", url, data });
    if (beacon === "throws") throw new w.TypeError("sendBeacon failed");
    return beacon === "queues";
  };
  Object.defineProperty(w.navigator, "sendBeacon",
                        { configurable: true, value: beacon === "none" ? undefined : sendBeacon });
  w.fetch = (url, init) => {
    page.requests.push({ via: "fetch", url, init });
    if (fetchThrows) throw new w.TypeError("Failed to fetch");
    return w.Promise.resolve({ ok: true, status: 202 });
  };
  for (const Field of [w.HTMLInputElement, w.HTMLTextAreaElement, w.HTMLSelectElement]) {
    const { get, set } = Object.getOwnPropertyDescriptor(Field.prototype, "value");
    Object.defineProperty(Field.prototype, "value", {
      configurable: true,
      get() {
        if (byScript()) page.reads.push(`${this.id || this.nodeName}.value`);
        return get.call(this);
      },
      set(text) { set.call(this, text); },
    });
  }
  // jsdom cannot leave the page for the form's post: the page keeps it (the beacon's listener still sees the submit)
  w.document.querySelector("form")?.addEventListener("submit", (event) => event.preventDefault());
  if (settings !== null) w.PHISH_BEACON = settings;
  const loaded = new Promise((resolve) => { w.addEventListener("load", resolve); });
  // the page read, just before DOMContentLoaded: what had been sent by then; the reading's time passes
  w.document.addEventListener("readystatechange", () => {
    if (w.document.readyState !== "interactive") return;
    page.sentBeforeContentLoaded = page.requests.length;
    pass(reading);
  });

  // the script's own run, every listener it adds written down
  const run = () => {
    const { addEventListener } = w.EventTarget.prototype;
    w.EventTarget.prototype.addEventListener = function listen(type, ...rest) {
      page.listens.push(`${this === w ? "window" : this === w.document ? "document" : this.nodeName} ${type}`);
      return addEventListener.call(this, type, ...rest);
    };
    try {
      w.eval(`${BEACON}\n//# sourceURL=${SOURCE}\n`);
    } finally {
      w.EventTarget.prototype.addEventListener = addEventListener;
    }
    page.sentAtRun = page.requests.length;
  };
  // the load's pageshow (persisted false), as a browser fires it once the load's own handlers have run (the HTML
  // standard's "the end") - jsdom fires none in this harness, at any `at` (probed in R-d2; N3445)
  const showAtLoad = () => w.dispatchEvent(new w.PageTransitionEvent("pageshow", { persisted: false }));
  if (at === "loading") {
    run();
    w.addEventListener("load", showAtLoad);
  } else {
    await new Promise((resolve, reject) => {
      const [target, type] = at === "interactive" ? [w.document, "readystatechange"] : [w, "load"];
      target.addEventListener(type, function once() {
        if (at === "interactive" && w.document.readyState !== "interactive") return;
        target.removeEventListener(type, once);
        try { run(); resolve(); } catch (error) { reject(error); }
      });
      w.addEventListener("load", showAtLoad);         // after the run's own listener (at "complete")
    });
  }

  const find = (selector) => w.document.querySelector(selector);
  const typed = new Map();
  const counting = (event, facts) => {
    for (const fact of facts) {
      const value = event[fact];
      Object.defineProperty(event, fact, {
        get() {
          if (byScript()) page.reads.push(`${event.type}.${fact}`);
          return value;
        },
      });
    }
    return event;
  };
  return Object.assign(page, {
    loaded: () => loaded,
    wait(ms) { runUntil(mono + ms); },
    late(ms) { pass(ms); },
    setClock(ms) { now += ms; },          // the wall clock alone is set forward, or back (ms below 0)
    behind(ms) { behind = ms; },          // performance.now alone reads this much less than the timers' clock
    timersLeft: () => timers.length,
    focus(selector) {
      const field = find(selector);
      field.focus();
      if (w.document.activeElement !== field) throw new Error(`${selector} took no focus`);
    },
    // as a person types: the field focused, then key by key - keydown, keypress, the value changed, input, keyup
    type(selector, text) {
      page.focus(selector);
      const field = find(selector);
      for (const key of text) {
        typed.set(field, (typed.get(field) ?? "") + key);
        field.dispatchEvent(counting(new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }), KEY_FACTS));
        field.dispatchEvent(counting(new w.KeyboardEvent("keypress", { key, bubbles: true, cancelable: true }), KEY_FACTS));
        field.value = typed.get(field);
        field.dispatchEvent(counting(new w.InputEvent("input", { data: key, inputType: "insertText", bubbles: true }),
                                     ["data"]));
        field.dispatchEvent(counting(new w.KeyboardEvent("keyup", { key, bubbles: true, cancelable: true }), KEY_FACTS));
      }
    },
    hide() { visibility = "hidden"; w.document.dispatchEvent(new w.Event("visibilitychange", { bubbles: true })); },
    show() { visibility = "visible"; w.document.dispatchEvent(new w.Event("visibilitychange", { bubbles: true })); },
    pagehide(persisted = false) { w.dispatchEvent(new w.PageTransitionEvent("pagehide", { persisted })); },
    // the page shown again from the back-forward cache (no visibilitychange on the way back here)
    pageshow() { w.dispatchEvent(new w.PageTransitionEvent("pageshow", { persisted: true })); },
    // leaving the page, in the HTML standard's order: pagehide, then the page hidden
    leave() { page.pagehide(); page.hide(); },
    submit() { find("#go").click(); },
    // what was sent, in order: each request's way, its address, and the JSON it carried, read back
    async sent() {
      return Promise.all(page.requests.map(async ({ via, url, data, init }) => {
        if (via === "sendBeacon") return { via, url, blob: data.type, payload: JSON.parse(await data.text()) };
        const { body: json, ...rest } = init;
        return { via, url, init: { ...rest, headers: { ...rest.headers } }, payload: JSON.parse(json) };
      }));
    },
    async events() { return (await page.sent()).map((request) => request.payload.events); },
  });
}

// A whole visit: the password typed into, 30 s, the form sent, the tab hidden, the page left.
function visit(page) {
  page.type("#password", "correct horse 7");
  page.wait(30_000);
  page.submit();
  page.hide();
  page.leave();
}

describe("19 December's real run (the build plan's section 4), replayed - with R6", () => {
  test("load, the password field, typing, 76 s, leaving: clicked, field_focus, the stay as it passes 10 s, then the "
       + "stay with typed_no_submit", async () => {
    const page = await landing();
    expect(page.listens).toEqual(["document focusin", "document input", "document submit",
                                  "document visibilitychange", "window pagehide", "window pageshow"]);  // no key one
    expect(page.armed).toEqual([PASSES]);                    // one timer: the stay's first passing of 10 s
    expect(await page.sent()).toEqual([queued(CLICKED)]);
    page.wait(4_000);
    page.type("#password", "correct horse 7");
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS)]);
    page.wait(72_400);
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS), queued(stay(11))]);
    page.leave();
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS), queued(stay(11)),
                                       queued(stay(76, true))]);                              // 76.4 s -> 76
    expect(JSON.stringify(await page.sent())).not.toContain("horse");
  });
});

describe("silent without the beacon's address, the organisation or a rid: nothing sent, no listener added, no timer "
         + "armed", () => {
  test.each([
    { why: "no settings on the page", settings: null, query: `?rid=${RID}` },
    { why: "no address", settings: { tenantId: TENANT, token: TOKEN }, query: `?rid=${RID}` },
    { why: "an empty address", settings: { ...SETTINGS, endpoint: "" }, query: `?rid=${RID}` },
    { why: "no organisation", settings: { endpoint: ENDPOINT, token: TOKEN }, query: `?rid=${RID}` },
    { why: "an empty organisation", settings: { ...SETTINGS, tenantId: "" }, query: `?rid=${RID}` },
    { why: "no rid in the address or the settings (the page opened outside a campaign)", settings: SETTINGS,
      query: "" },
    { why: "an empty ?rid=", settings: SETTINGS, query: "?rid=" },
    { why: "an empty rid in the settings, none in the address", settings: { ...SETTINGS, rid: "" }, query: "?id=7" },
  ])("$why", async ({ settings, query }) => {
    const page = await landing({ settings, query, at: "loading" });
    await page.loaded();
    visit(page);
    expect(page.requests).toEqual([]);
    expect(page.listens).toEqual([]);
    expect(page.armed).toEqual([]);
  });
});

describe("the rid: from ?rid=, or the settings' own, which wins", () => {
  test("from the page's address, among its other parameters", async () => {
    const page = await landing({ query: `?utm_source=mail&rid=${RID}&x=1` });
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });

  test("the settings' rid wins over ?rid=", async () => {
    const page = await landing({ settings: { ...SETTINGS, rid: "fromCfg" } });
    expect(await page.sent()).toEqual([queued(CLICKED, { rid: "fromCfg" })]);
  });

  test("the settings' rid alone, the address carrying none (the README's rid: \"{{.RId}}\")", async () => {
    const page = await landing({ settings: { ...SETTINGS, rid: "fromCfg" }, query: "" });
    expect(await page.sent()).toEqual([queued(CLICKED, { rid: "fromCfg" })]);
  });

  test("an empty rid in the settings: ?rid= is read", async () => {
    const page = await landing({ settings: { ...SETTINGS, rid: "" } });
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });

  test("a rid given as a number is sent as text", async () => {
    const page = await landing({ settings: { ...SETTINGS, rid: 4021 }, query: "" });
    expect(await page.sent()).toEqual([queued(CLICKED, { rid: "4021" })]);
  });
});

describe("clicked: once, at load", () => {
  test("a script in the head, run while the page loads: nothing until DOMContentLoaded, then one; a page that fires "
       + "DOMContentLoaded again gets no second", async () => {
    const page = await landing({ at: "loading" });
    expect(page.listens).toEqual(["document focusin", "document input", "document submit", "document DOMContentLoaded",
                                  "document visibilitychange", "window pagehide", "window pageshow"]);
    expect(page.sentAtRun).toBe(0);
    await page.loaded();
    expect(page.sentBeforeContentLoaded).toBe(0);
    expect(await page.sent()).toEqual([queued(CLICKED)]);
    page.window.document.dispatchEvent(new page.window.Event("DOMContentLoaded", { bubbles: true }));
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });

  test("a defer script (the README's snippet), run before DOMContentLoaded: at once, during its run", async () => {
    const page = await landing({ at: "interactive" });
    expect(page.sentAtRun).toBe(1);
    await page.loaded();
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });

  test("a script run after the page's load: at once, during its run", async () => {
    const page = await landing({ at: "complete" });
    expect(page.sentAtRun).toBe(1);
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });
});

describe("field_focus: once, for a password field or an input whose name, id or autocomplete hints at a credential",
         () => {
  test.each([
    { why: "a password field, with no name, id or autocomplete", field: '<input type="password">' },
    { why: "its name: pass", field: '<input name="pass">' },
    { why: "its name: pwd", field: '<input name="pwd">' },
    { why: "its name: otp", field: '<input name="otp">' },
    { why: "its name: secret", field: '<input name="secret">' },
    { why: "its name: user", field: '<input name="user">' },
    { why: "its name: email", field: '<input name="email">' },
    { why: "its name: login", field: '<input name="login">' },
    { why: "its name: account", field: '<input name="account">' },
    { why: "its id: loginBox", field: '<input id="loginBox">' },
    { why: "its autocomplete: username", field: '<input autocomplete="username">' },
    { why: "its autocomplete: current-password", field: '<input autocomplete="current-password">' },
    { why: "its name in capitals: UserName", field: '<input name="UserName">' },
    { why: "a word inside the name: passcode (the words need not stand alone)", field: '<input name="passcode">' },
  ])("$why", async ({ field }) => {
    const page = await landing({ body: field });
    page.focus("input");
    expect(await page.events()).toEqual([CLICKED, FOCUS]);
  });

  test.each([
    { why: "a search box", field: '<input type="search" name="q">' },
    { why: "an email field with no name, id or autocomplete: of the types only password counts",
      field: '<input type="email">' },
    { why: "a one-time code field: none of the words", field: '<input autocomplete="one-time-code">' },
    { why: "a person's name", field: '<input name="first_name" id="first" autocomplete="given-name">' },
    { why: "a textarea, whatever its name", field: '<textarea name="password"></textarea>' },
    { why: "a select, whatever its name", field: '<select name="account"><option>a</option></select>' },
    { why: "a button, whatever its name", field: '<button type="button" name="login">Sign in</button>' },
  ])("not $why", async ({ field }) => {
    const page = await landing({ body: field });
    page.focus("input, textarea, select, button");
    expect(await page.events()).toEqual([CLICKED]);
  });

  test("once: the password field, the email field, the search box, the password again - one field_focus", async () => {
    const page = await landing();
    page.focus("#password");
    page.focus("#email");
    page.focus("#q");
    page.focus("#password");
    expect(await page.events()).toEqual([CLICKED, FOCUS]);
  });

  test("a field that is no credential, focused first, does not use the once up", async () => {
    const page = await landing();
    page.focus("#q");
    expect(await page.events()).toEqual([CLICKED]);
    page.focus("#email");
    expect(await page.events()).toEqual([CLICKED, FOCUS]);
  });
});

describe("typing: a boolean, never what was typed", () => {
  test("typed into the password and the email field: typed_no_submit with the stay at the hide, whatever the keys",
       async () => {
    const page = await landing();
    page.type("#password", "correct horse 7");
    page.type("#email", "someone@example.test");
    page.wait(9_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(9, true)]);
    const all = JSON.stringify(await page.sent());
    for (const text of ["correct", "horse", "someone", "example.test"]) expect(all).not.toContain(text);
  });

  test("typing into any input counts - a search box too", async () => {
    const page = await landing();
    page.type("#q", "invoice");
    page.wait(2_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(2, true)]);
  });

  test("typing into a textarea does not count", async () => {
    const page = await landing();
    page.type("#note", "hello");
    page.wait(2_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(2)]);
  });

  test("nothing typed: the stay alone", async () => {
    const page = await landing();
    page.focus("#password");
    page.wait(2_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(2)]);
  });

  test("typed, then the form sent: nothing at the send, the stay alone at the leaving - no typed_no_submit, and no "
       + "submitted event: the post is the server's to report", async () => {
    const page = await landing();
    page.type("#password", "correct horse 7");
    page.wait(9_000);
    page.submit();
    expect(await page.events()).toEqual([CLICKED, FOCUS]);
    page.wait(1_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(10)]);
  });

  test("the typing at every hide until the form is sent, then never again", async () => {
    const page = await landing();
    page.type("#password", "x");
    page.wait(2_000);
    page.hide();
    page.wait(1_000);                             // hidden: not counted
    page.show();
    page.wait(1_000);
    page.hide();
    page.show();
    page.submit();
    page.wait(1_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(2, true), stay(3, true), stay(4)]);
  });

  test("typed while away is still told: shown, typed, hidden - with the typing", async () => {
    const page = await landing();
    page.wait(1_000);
    page.hide();
    page.show();
    page.type("#q", "y");
    page.wait(1_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(1), stay(2, true)]);
  });
});

describe("the stay: when it first passes 10 s, then at every hide (with the typing unless the form was sent), never "
         + "beyond the beacon's limits", () => {
  test("at 10.5 s shown - from the script's start, on a page shown throughout - the first stay above 10 s as sent "
       + "(11), alone - and only once", async () => {
    const page = await landing();
    page.type("#password", "x");
    page.wait(PASSES - 1);
    expect(await page.events()).toEqual([CLICKED, FOCUS]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(11)]);
    page.wait(600_000);
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(11)]);
    expect(page.timersLeft()).toBe(0);
  });

  test("its 10 s is the engine's: a stay scores only above DWELL_THRESHOLD_SECONDS", () => {
    const constants = read("backend", "app", "scoring", "constants.py");
    expect(constants).toMatch(/^DWELL_THRESHOLD_SECONDS = 10 /m);
    expect(read("backend", "app", "scoring", "engine.py"))
      .toContain('e.event_type == "dwell" and (e.value or 0) > C.DWELL_THRESHOLD_SECONDS');
  });

  test("a stay above 10 s already sent at a hide: its timer cleared there, nothing more", async () => {
    const page = await landing();
    page.late(12_000);                          // the timer held back past 10.5 s (a busy page's runs late)
    page.hide();
    page.wait(0);
    expect(await page.events()).toEqual([CLICKED, stay(12)]);
    expect(page.timersLeft()).toBe(0);
  });

  test("a stay of exactly 10 s sent at a hide does not count as passing: the timer, armed again at the show for the "
       + "rest, still sends 11", async () => {
    const page = await landing();
    page.wait(10_000);
    page.pagehide();
    page.pageshow();
    expect(page.armed).toEqual([PASSES, 500]);
    page.wait(499);
    expect(await page.events()).toEqual([CLICKED, stay(10)]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(10), stay(11)]);
  });

  test("performance.now() rounded below the timer's own clock as it fires: nothing sent yet - a stay of 10 would not "
       + "score -, the timer waits the millisecond left, then sends 11, once", async () => {
    const page = await landing();
    page.wait(5_000);
    page.behind(0.4);
    page.wait(PASSES - 5_000);                  // the timer's own 10.5 s: the stay reads 10,499.6 ms
    expect(await page.events()).toEqual([CLICKED]);
    expect(page.armed).toEqual([PASSES, 1]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
    page.wait(600_000);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
    expect(page.timersLeft()).toBe(0);
  });

  test("without performance.now, the clock set back: the timer waits until the stay as sent passes 10 s", async () => {
    const page = await landing({ clock: "wall" });
    page.wait(2_000);
    page.setClock(-5_000);                      // the stay now reads -3 s
    page.wait(PASSES - 2_000);                  // the timer's own 10.5 s: the stay reads 5.5 s
    expect(await page.events()).toEqual([CLICKED]);
    page.wait(4_999);
    expect(await page.events()).toEqual([CLICKED]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
  });

  test("the tab hidden, shown, hidden again: the stay each time, as shown so far; the form sent, then the page left "
       + "while hidden: nothing more", async () => {
    const page = await landing();
    page.type("#password", "x");
    page.wait(20_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(11), stay(20, true)]);
    page.wait(5_000);
    page.show();
    page.wait(3_000);
    page.hide();
    page.submit();
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(11), stay(20, true), stay(23, true)]);
  });

  test("hidden and at once shown and hidden again: the stay as shown so far again, with the typing", async () => {
    const page = await landing();
    page.type("#q", "y");
    page.wait(4_000);
    page.hide();
    page.wait(5_000);
    page.show();
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(4, true), stay(4, true)]);
  });

  test("the page shown (visibilitychange to visible) sends nothing", async () => {
    const page = await landing();
    page.wait(3_000);
    page.show();
    expect(await page.events()).toEqual([CLICKED]);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(3)]);
  });

  test("pagehide alone, with no change of visibility: the stay", async () => {
    const page = await landing();
    page.wait(3_000);
    page.pagehide();
    expect(await page.events()).toEqual([CLICKED, stay(3)]);
  });

  test("one leaving - pagehide, then the page hidden: one request", async () => {
    const page = await landing();
    page.wait(3_000);
    page.leave();
    page.hide();
    page.pagehide();
    expect(await page.events()).toEqual([CLICKED, stay(3)]);
  });

  test("left for the back-forward cache, shown again from it, left again: the stay each time, the time in the cache "
       + "not counted", async () => {
    const page = await landing();
    page.wait(3_000);
    page.pagehide(true);
    page.wait(2_000);
    page.pageshow();
    page.wait(2_000);
    page.pagehide(true);
    expect(await page.events()).toEqual([CLICKED, stay(3), stay(5)]);
  });

  test("the form sent: nothing then; the stay at the hide after it, once for the leaving", async () => {
    const page = await landing();
    page.wait(4_000);
    page.submit();
    expect(await page.events()).toEqual([CLICKED]);
    page.hide();
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(4)]);
  });

  test("the click and the field focus never again at a hide", async () => {
    const page = await landing();
    page.focus("#password");
    for (let i = 0; i < 3; i += 1) {
      page.wait(1_000);
      page.hide();
      page.show();
      page.focus("#email");
    }
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(1), stay(2), stay(3)]);
  });

  test.each([
    [0, 0], [1_499, 1], [1_500, 2], [9_499, 9], [76_400, 76],
  ])("%i ms on the page: %i seconds, rounded", async (ms, seconds) => {
    const page = await landing();
    page.wait(ms);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, ...(ms >= PASSES ? [stay(11)] : []), stay(seconds)]);
  });

  test.each([
    [CAP * 1_000 + 499, CAP], [CAP * 1_000 + 500, CAP], [3 * CAP * 1_000, CAP],
  ])("%i ms on the page: never beyond the beacon's limit, %i seconds - a longer one is refused with its batch",
     async (ms, seconds) => {
    const page = await landing();
    page.type("#q", "z");
    page.wait(ms);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(11), stay(seconds, true)]);
  });

  test("without performance.now, the clock set back before the hide: never below 0 - a stay below 0 is refused with its batch",
       async () => {
    const page = await landing({ clock: "wall" });
    page.type("#q", "z");
    page.wait(1_000);
    page.setClock(-60_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(0, true)]);
  });

  test("counted from the script's start, not from DOMContentLoaded (and its click)", async () => {
    const page = await landing({ at: "loading", reading: 5_000 });
    await page.loaded();
    page.wait(4_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(9)]);
  });

  test("its 10 s counted from the script's start too", async () => {
    const page = await landing({ at: "loading", reading: 5_000 });
    await page.loaded();
    page.wait(PASSES - 5_000 - 1);
    expect(await page.events()).toEqual([CLICKED]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
  });
});

describe("the stay is the time the page is shown: paused at each hide, resumed at each show; the 10 s report when "
         + "the shown time first passes 10 s (R-d2 - the fifth adversarial check's rd-1)", () => {
  test("seen 3 s, then hidden for a minute and closed: the stay of 3 alone - the hidden tab's minute adds nothing, and "
       + "no 10 s report (the check's probe)", async () => {
    const page = await landing();
    page.wait(3_000);
    page.hide();
    expect(page.timersLeft()).toBe(0);                // the 10 s timer cleared at the hide
    page.wait(60_000);
    page.pagehide();
    expect(await page.events()).toEqual([CLICKED, stay(3)]);
  });

  test("the demo's flow: shown 12 s - the 10 s report at 10.5 s shown; away to the console; back 5 s; away: a stay "
       + "of 17", async () => {
    const page = await landing();
    page.wait(PASSES);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
    page.wait(12_000 - PASSES);
    page.hide();
    page.wait(60_000);
    page.show();
    expect(page.armed).toEqual([PASSES]);             // passed already: no timer at the show
    page.wait(5_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(11), stay(12), stay(17)]);
  });

  test("the 10 s timer cleared at each hide and armed again at each show for the rest of the 10.5 s", async () => {
    const page = await landing();
    page.wait(3_000);
    page.hide();
    page.wait(30_000);
    page.show();
    expect(page.armed).toEqual([PASSES, PASSES - 3_000]);
    page.wait(4_000);
    page.hide();
    expect(page.timersLeft()).toBe(0);
    page.wait(30_000);
    page.show();
    expect(page.armed).toEqual([PASSES, PASSES - 3_000, PASSES - 7_000]);
    page.wait(PASSES - 7_000 - 1);
    expect(await page.events()).toEqual([CLICKED, stay(3), stay(7)]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(3), stay(7), stay(11)]);
    expect(page.timersLeft()).toBe(0);
  });

  test("a return from the back-forward cache resumes the count and the 10 s timer; the minute in the cache adds "
       + "nothing", async () => {
    const page = await landing();
    page.wait(8_000);
    page.pagehide(true);
    expect(page.timersLeft()).toBe(0);
    page.wait(60_000);
    expect(await page.events()).toEqual([CLICKED, stay(8)]);
    page.pageshow();
    expect(page.armed).toEqual([PASSES, PASSES - 8_000]);
    page.wait(PASSES - 8_000);
    expect(await page.events()).toEqual([CLICKED, stay(8), stay(11)]);
    page.wait(12_000 - PASSES);
    page.pagehide(true);
    expect(await page.events()).toEqual([CLICKED, stay(8), stay(11), stay(12)]);
  });

  test("a page loaded hidden (a tab opened in the background) counts from its first show: no timer until then, the "
       + "load's pageshow starts nothing", async () => {
    const page = await landing({ shown: false });
    await page.loaded();                              // jsdom's pageshow after the load, the page still hidden
    expect(page.armed).toEqual([]);
    page.wait(60_000);
    expect(await page.events()).toEqual([CLICKED]);
    page.show();
    expect(page.armed).toEqual([PASSES]);
    page.wait(4_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(4)]);
    page.wait(60_000);
    page.show();
    expect(page.armed).toEqual([PASSES, PASSES - 4_000]);
    page.wait(PASSES - 4_000);
    expect(await page.events()).toEqual([CLICKED, stay(4), stay(11)]);
  });

  test("a page loaded hidden and left before it was ever shown: one stay of 0 at its leaving, as at any hide - "
       + "nothing counted (N3442)", async () => {
    const page = await landing({ shown: false, at: "loading" });
    await page.loaded();
    page.wait(60_000);
    page.leave();
    page.pagehide();
    expect(await page.events()).toEqual([CLICKED, stay(0)]);
    expect(page.armed).toEqual([]);
  });

  test("the typing is never lost to what the page's visibility says: typed into a page that reads hidden, then left "
       + "- the typing with the stay of 0 (N3442)", async () => {
    const page = await landing({ shown: false });
    page.type("#q", "z");
    page.wait(5_000);
    page.pagehide();
    expect(await page.events()).toEqual([CLICKED, stay(0, true)]);
  });

  test.each(["loading", "interactive", "complete"])("the load's pageshow - one, after the load, as a browser fires it "
                                                    + "(the harness's; jsdom fires none) - restarts nothing (at %s)",
                                                    async (at) => {
    const page = await landing({ at, reading: 3_000 });
    await page.loaded();
    expect(page.shows).toEqual([false]);
    page.wait(1_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(at === "loading" ? 4 : 1)]);
    expect(page.armed).toEqual([PASSES]);
  });

  test("shown again while shown - visibilitychange to visible, a pageshow - restarts nothing: the count goes on, no "
       + "second timer", async () => {
    const page = await landing();
    page.wait(3_000);
    page.show();
    page.pageshow();
    expect(page.armed).toEqual([PASSES]);
    page.wait(PASSES - 3_000);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
    page.wait(1_500);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(11), stay(12)]);
  });

  test("without performance.now, the clock set back during a later showing takes away none of the time shown before it", async () => {
    const page = await landing({ clock: "wall" });
    page.wait(5_000);
    page.hide();
    page.show();
    page.setClock(-60_000);                           // this showing now reads -58 s at its hide: none
    page.wait(2_000);
    page.hide();
    page.show();
    page.wait(3_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(5), stay(5), stay(8)]);
  });

  test("without performance.now, the clock set back: the timer, armed again for the rest, is cleared at a hide too", async () => {
    const page = await landing({ clock: "wall" });
    page.wait(2_000);
    page.setClock(-5_000);
    page.wait(PASSES - 2_000);                      // the timer's own 10.5 s: 5.5 s shown - armed again for 5 s
    expect(page.armed).toEqual([PASSES, 5_000]);
    page.hide();
    expect(page.timersLeft()).toBe(0);
    page.wait(60_000);
    expect(await page.events()).toEqual([CLICKED, stay(6)]);
  });

  test("without performance.now, the clock set back while hidden changes nothing: hidden time is never read", async () => {
    const page = await landing({ clock: "wall" });
    page.wait(5_000);
    page.hide();
    page.setClock(-60_000);
    page.wait(1_000);
    page.show();
    page.wait(3_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(5), stay(8)]);
  });
});

describe("the time shown is performance.now()'s: the computer's clock set forward or back changes nothing (R-g - the "
         + "sixth adversarial check's rd2-1)", () => {
  test.each([
    ["set forward an hour", 3_600_000], ["set forward 20 s", 20_000], ["set back a minute", -60_000],
  ])("looked at for 3 s, the clock %s meanwhile: a stay of 3", async (_, step) => {
    const page = await landing();
    page.wait(2_000);
    page.setClock(step);
    page.wait(1_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(3)]);
  });

  test.each([["forward an hour", 3_600_000], ["back a minute", -60_000]])(
    "the 10 s report at 10.5 s shown all the same, the clock set %s before it; then the whole stay", async (_, step) => {
    const page = await landing();
    page.wait(5_000);
    page.setClock(step);
    page.wait(PASSES - 5_000 - 1);
    expect(await page.events()).toEqual([CLICKED]);
    page.wait(1);
    expect(await page.events()).toEqual([CLICKED, stay(11)]);
    expect(page.armed).toEqual([PASSES]);                    // no second wait
    page.wait(35_000 - PASSES);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(11), stay(35)]);
  });

  test("set forward and back in the background and in a later showing: the time shown alone", async () => {
    const page = await landing();
    page.wait(4_000);
    page.hide();
    page.setClock(3_600_000);
    page.wait(30_000);
    page.show();
    expect(page.armed).toEqual([PASSES, PASSES - 4_000]);
    page.wait(1_000);
    page.setClock(-7_200_000);
    page.wait(2_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, stay(4), stay(7)]);
  });

  test("the computer's clock is never read", async () => {
    const page = await landing();
    visit(page);
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(11), stay(30)]);
    expect(page.wallReads).toBe(0);
  });

  test("performance.now() counts parts of a millisecond, a timer whole ones: armed for the rest rounded up, never "
       + "early", async () => {
    const page = await landing();
    page.wait(3_000.25);
    page.hide();
    page.show();
    expect(page.armed).toEqual([PASSES, 7_500]);             // 7,499.75 ms left
    page.wait(7_500);
    expect(await page.events()).toEqual([CLICKED, stay(3), stay(11)]);
    expect(page.armed).toEqual([PASSES, 7_500]);
  });

  test.each(["wall", "bare"])("a browser without performance.now (%s) counts by Date.now(): the stay, paused while "
                              + "hidden, and the 10 s report", async (clock) => {
    const page = await landing({ clock });
    page.wait(4_000);
    page.hide();
    page.wait(60_000);
    page.show();
    page.wait(PASSES - 4_000);
    page.wait(1_500);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(4), stay(11), stay(12)]);
    expect(page.wallReads).toBeGreaterThan(0);
  });
});

describe("each request: {token, rid, events} to the address with ?tenant_id=, by sendBeacon as a JSON Blob, "
         + "else by fetch", () => {
  test("by sendBeacon when the browser has it - a Blob of the page's own, application/json; never fetch", async () => {
    const page = await landing();
    expect(page.requests).toHaveLength(1);
    expect(page.requests[0].data).toBeInstanceOf(page.window.Blob);
    expect(await page.sent()).toEqual([queued(CLICKED)]);
  });

  test("no token in the settings: the token null", async () => {
    const page = await landing({ settings: { endpoint: ENDPOINT, tenantId: TENANT } });
    expect(await page.sent()).toEqual([queued(CLICKED, { token: null })]);
  });

  test("the organisation's id escaped in the address", async () => {
    const page = await landing({ settings: { ...SETTINGS, tenantId: "a b&c/d?" } });
    expect(await page.sent()).toEqual([queued(CLICKED, { url: `${ENDPOINT}?tenant_id=a%20b%26c%2Fd%3F` })]);
  });

  test("no sendBeacon: every request by fetch - POST, JSON, keepalive, cors", async () => {
    const page = await landing({ beacon: "none" });
    page.type("#password", "x");
    page.wait(12_000);
    page.leave();
    expect(await page.sent()).toEqual([fetched(CLICKED), fetched(FOCUS), fetched(stay(11)), fetched(stay(12, true))]);
  });

  test("sendBeacon throws: each request again by fetch, the same", async () => {
    const page = await landing({ beacon: "throws" });
    page.focus("#password");
    page.wait(12_000);
    page.leave();
    expect(await page.sent()).toEqual([queued(CLICKED), fetched(CLICKED), queued(FOCUS), fetched(FOCUS),
                                       queued(stay(11)), fetched(stay(11)), queued(stay(12)), fetched(stay(12))]);
  });

  test("sendBeacon answers false (it could not queue the data): no fetch - today its answer is not read", async () => {
    const page = await landing({ beacon: "full" });
    page.focus("#password");
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS)]);
  });

  test("no sendBeacon and fetch throws: nothing reaches the page, and the next events are still tried", async () => {
    const page = await landing({ beacon: "none", fetchThrows: true });
    page.focus("#password");
    page.leave();
    expect(await page.sent()).toEqual([fetched(CLICKED), fetched(FOCUS), fetched(stay(0))]);
  });

  test("sendBeacon and fetch both throw: nothing reaches the page", async () => {
    const page = await landing({ beacon: "throws", fetchThrows: true });
    page.leave();
    expect(await page.sent()).toEqual([queued(CLICKED), fetched(CLICKED), queued(stay(0)), fetched(stay(0))]);
  });
});
