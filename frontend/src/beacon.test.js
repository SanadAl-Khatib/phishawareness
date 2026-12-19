// Phase 9c, chat 67 (the build plan's stage 0c, item B0; TR-06, BD-14): the first test of instrumentation/beacon.js,
// the script a simulation's landing page loads. It pins what the script does TODAY - the script is not changed - as
// 19 December's real run saw it (the build plan's section 4: "clicked" at load, "field_focus" on the password field,
// the stay and "typed_no_submit" when the page was left). R6 (decision 21 (1)) changes the script test-first here.
//
// Each test opens a landing page of its own: a new jsdom window at the page's address, the beacon's settings in
// window.PHISH_BEACON, then the file's text run in that window, as a browser runs a page's script - not in the console
// test's own window, where the console's modules listen (api.js adds a visibilitychange listener at import, and
// src/test/setup.js imports api.js) and the beacon's listeners and once-flags would outlive the test (design call
// N3140). Only the page's outermost I/O is replaced: navigator.sendBeacon and fetch (jsdom has neither; on every page
// both are the test's own, so nothing is ever sent), the page's clock (its own Date.now) and its visibility (jsdom
// keeps "prerender") (N3141). Every read of a field's value, and of the character a key or input event carries, made
// by the script's own code is counted (jsdom's selector engine reads each key event's `key` itself): after each test
// there must have been none, and nothing written to the page's console or thrown into it (N3143). Some pins go past
// the brief's list - each is today's behaviour, for R6 to keep or change (N3142).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { JSDOM, VirtualConsole } from "jsdom";
import { afterEach, describe, expect, test } from "vitest";

const BEACON = readFileSync(join(process.cwd(), "..", "instrumentation", "beacon.js"), "utf-8");   // run from frontend/
const SOURCE = "instrumentation/beacon.js";            // the script's name in a stack trace (the sourceURL it runs as)

const ENDPOINT = "http://127.0.0.1:8000/api/v1/integrations/beacon/events";
const TENANT = "6e1d2f3a-4b5c-4d6e-8f70-819203a4b5c6";
const TOKEN = "made-up-beacon-token";
const RID = "q7RzK2w";                                 // a rid as GoPhish makes them: seven random characters
const SETTINGS = { endpoint: ENDPOINT, tenantId: TENANT, token: TOKEN };
const AT = `${ENDPOINT}?tenant_id=${TENANT}`;          // where every request goes (this tenant id needs no escaping)
const T0 = Date.UTC(2026, 11, 19, 8, 20);              // the page's clock when the script starts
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
// `fetchThrows`: fetch itself throws.
async function landing({ query = `?rid=${RID}`, settings = SETTINGS, at = "interactive", reading = 0,
                         beacon = "queues", fetchThrows = false, body = PAGE } = {}) {
  const page = { reads: [], said: [], listens: [], requests: [], sentAtRun: null, sentBeforeContentLoaded: null };
  const out = Object.fromEntries(CONSOLE.map((name) => [name, (...args) => page.said.push([name, ...args.map(String)])]));
  const dom = new JSDOM(`<!DOCTYPE html><html lang="en"><head><title>Sign in</title></head><body>${body}</body></html>`,
    { url: `http://127.0.0.1:8000/sim/l${query}`, runScripts: "outside-only",
      virtualConsole: new VirtualConsole().forwardTo(out) });
  const w = dom.window;
  page.window = w;
  pages.push(page);

  let now = T0;
  w.Date.now = () => now;
  let visibility = "visible";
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
    now += reading;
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
  if (at === "loading") {
    run();
  } else {
    await new Promise((resolve, reject) => {
      const [target, type] = at === "interactive" ? [w.document, "readystatechange"] : [w, "load"];
      target.addEventListener(type, function once() {
        if (at === "interactive" && w.document.readyState !== "interactive") return;
        target.removeEventListener(type, once);
        try { run(); resolve(); } catch (error) { reject(error); }
      });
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
    wait(ms) { now += ms; },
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
    pagehide() { w.dispatchEvent(new w.PageTransitionEvent("pagehide", { persisted: false })); },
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

describe("19 December's real run (the build plan's section 4), replayed", () => {
  test("load, the password field, typing, 76 s, leaving: clicked, field_focus, then the stay with typed_no_submit",
       async () => {
    const page = await landing();
    expect(page.listens).toEqual(["document focusin", "document input", "document submit",
                                  "document visibilitychange", "window pagehide"]);       // no key listener (N3142)
    expect(await page.sent()).toEqual([queued(CLICKED)]);
    page.wait(4_000);
    page.type("#password", "correct horse 7");
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS)]);
    page.wait(72_400);
    page.leave();
    expect(await page.sent()).toEqual([queued(CLICKED), queued(FOCUS), queued(stay(76, true))]);   // 76.4 s -> 76
    expect(JSON.stringify(await page.sent())).not.toContain("horse");
  });
});

describe("silent without the beacon's address, the organisation or a rid: nothing sent, no listener added", () => {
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
                                  "document visibilitychange", "window pagehide"]);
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
  test("typed into the password and the email field: one typed_no_submit after the stay, whatever the keys",
       async () => {
    const page = await landing();
    page.type("#password", "correct horse 7");
    page.type("#email", "someone@example.test");
    page.wait(12_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(12, true)]);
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

  test("typed, then the form sent: the stay alone, and no submitted event - the post is GoPhish's to report",
       async () => {
    const page = await landing();
    page.type("#password", "correct horse 7");
    page.wait(9_000);
    page.submit();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(9)]);
    page.wait(1_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(9)]);
  });
});

describe("the stay (with typed_no_submit): one request, sent once, at the first hide, page-hide or form sent", () => {
  test("the tab hidden: the stay; shown, hidden again, the form sent, the page left - nothing more", async () => {
    const page = await landing();
    page.type("#password", "x");
    page.wait(20_000);
    page.hide();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(20, true)]);
    page.wait(5_000);
    page.show();
    page.hide();
    page.submit();
    page.leave();
    expect(await page.events()).toEqual([CLICKED, FOCUS, stay(20, true)]);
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

  test("the form sent first: the stay then, and nothing at the hide and the leaving after", async () => {
    const page = await landing();
    page.wait(4_000);
    page.submit();
    page.hide();
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(4)]);
  });

  test.each([
    [0, 0], [1_499, 1], [1_500, 2], [76_400, 76],
  ])("%i ms on the page: %i seconds, rounded", async (ms, seconds) => {
    const page = await landing();
    page.wait(ms);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(seconds)]);
  });

  test("counted from the script's start, not from DOMContentLoaded (and its click)", async () => {
    const page = await landing({ at: "loading", reading: 5_000 });
    await page.loaded();
    page.wait(10_000);
    page.leave();
    expect(await page.events()).toEqual([CLICKED, stay(15)]);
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
    page.wait(11_000);
    page.leave();
    expect(await page.sent()).toEqual([fetched(CLICKED), fetched(FOCUS), fetched(stay(11, true))]);
  });

  test("sendBeacon throws: each request again by fetch, the same", async () => {
    const page = await landing({ beacon: "throws" });
    page.focus("#password");
    page.wait(11_000);
    page.leave();
    expect(await page.sent()).toEqual([queued(CLICKED), fetched(CLICKED), queued(FOCUS), fetched(FOCUS),
                                       queued(stay(11)), fetched(stay(11))]);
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
