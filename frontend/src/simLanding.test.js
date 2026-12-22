// Phase 9c, chat 69 (R-c, R4 - the build plan's section 7; TR-06, BD-14): the page a local run's link opens, as the
// backend's landing route serves it - read as files, the SpecPackaging.test.js pattern: backend/app/static/
// sim_landing.html, its three marks filled as backend/app/api/sim_landing.py fills them (the answer's nonce in every
// script and style tag; the beacon's settings, a JSON object, in its first script; backend/app/static/beacon.js
// without its opening comment in its second - chat 73, I-e: a strict tracker blocker never asked for the file) - and
// both run as the page is read, by the page itself, as a browser runs them. The page's own
// behaviour, not the beacon's rules (beacon.test.js holds those): the settings the route writes reach the beacon,
// which reports to the same-origin address for the organisation with its token and the rid it reads from the
// address (never from the page); the form posts an empty body to the page's own address; the beacon sees the page's
// credential fields and never what is typed. jsdom enforces no Content-Security-Policy: the policy is the route's
// pytest's and R11's browser run's. Only the page's outermost I/O is replaced - navigator.sendBeacon and fetch (jsdom
// has neither), its clock, its visibility - before its first script - so nothing is ever sent. The teaching page: no script, no form.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { JSDOM, VirtualConsole } from "jsdom";
import { afterEach, describe, expect, test } from "vitest";

const read = (...path) => readFileSync(join(process.cwd(), "..", ...path), "utf-8");      // run from frontend/
const PAGE = read("backend", "app", "static", "sim_landing.html");
const TEACHING = read("backend", "app", "static", "sim_teaching.html");
const BEACON = read("backend", "app", "static", "beacon.js");

const NONCE = "bm9uY2Utb2YtdGhpcy1wYWdl";
const TENANT = "6e1d2f3a-4b5c-4d6e-8f70-819203a4b5c6";
const TOKEN = "made-up-beacon-token";
const RID = "Ab3_k9Zq-7Lm2Np4Rs6Tu8";                   // a local run's: 22 characters of token_urlsafe(16)
const ADDRESS = `http://127.0.0.1:8000/sim/l?rid=${RID}`;
const ENDPOINT = "/sim/seen";                           // the route's (sim_landing.SIGNALS): same-origin
const SETTINGS = { endpoint: ENDPOINT, tenantId: TENANT, token: TOKEN };
const AT = `http://127.0.0.1:8000${ENDPOINT}?tenant_id=${TENANT}`;
const OPENED = 812.25;                                 // the page's performance.now() when the beacon starts

// The page as the route fills it: the script without its opening comment, then the nonce, then the settings
// (json.dumps of these plain values is JSON.stringify's text; the route's escapes of <, >, &, U+2028 and U+2029, and
// that its script is this one, are its pytest's). Functions, so no `$` of a text is read as a pattern.
const SCRIPT = BEACON.slice(BEACON.indexOf("*/") + 2).trim();
const filled = (template, settings) => template.replace("{{script}}", () => SCRIPT)
  .replaceAll("{{nonce}}", NONCE).replace("{{settings}}", () => JSON.stringify(settings));

// Is the page's own code asking? (An inline script's frames carry the page's address; a read by jsdom or by this
// test carries none.)
function byScript() {
  const limit = Error.stackTraceLimit;
  Error.stackTraceLimit = Infinity;
  try {
    return new Error().stack.includes("http://127.0.0.1:8000/sim/l");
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

// The page opened at ADDRESS, its scripts run as the page is read, until it is loaded.
async function open({ template = PAGE, settings = SETTINGS, address = ADDRESS } = {}) {
  const page = { reads: [], said: [], requests: [] };
  const out = (...args) => page.said.push(args.map(String));
  const vc = new VirtualConsole();
  for (const name of ["error", "warn", "log", "info", "debug"]) vc.on(name, out);
  vc.on("jsdomError", (error) => page.said.push(["jsdomError", String(error)]));
  let now = OPENED;
  let visibility = "visible";
  const beforeParse = (w) => {
    page.window = w;
    pages.push(page);
    Object.defineProperty(w.performance, "now", { configurable: true, value: () => now });
    Object.defineProperty(w.document, "visibilityState", { configurable: true, get: () => visibility });
    Object.defineProperty(w.navigator, "sendBeacon", {
      configurable: true,
      value: (url, data) => { page.requests.push({ via: "sendBeacon", url, data }); return true; },
    });
    w.fetch = (url, init) => { page.requests.push({ via: "fetch", url, init }); return w.Promise.resolve({ ok: true }); };
    const { get, set } = Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, "value");
    Object.defineProperty(w.HTMLInputElement.prototype, "value", {
      configurable: true,
      get() {
        if (byScript()) page.reads.push(`${this.id}.value`);
        return get.call(this);
      },
      set(text) { set.call(this, text); },
    });
  };
  const dom = new JSDOM(filled(template, settings), { url: address, runScripts: "dangerously", virtualConsole: vc,
    beforeParse });
  const w = dom.window;
  // jsdom cannot leave the page for the form's post: the page keeps it (the beacon's listener still sees the submit)
  w.document.querySelector("form")?.addEventListener("submit", (event) => event.preventDefault());
  if (w.document.readyState !== "complete") await new Promise((resolve) => { w.addEventListener("load", resolve); });
  return Object.assign(page, {
    find: (selector) => w.document.querySelector(selector),
    type(selector, text) {
      const field = w.document.querySelector(selector);
      field.focus();
      for (const key of text) {
        field.value = `${field.value}${key}`;
        field.dispatchEvent(new w.InputEvent("input", { data: key, inputType: "insertText", bubbles: true }));
      }
    },
    wait(ms) { now += ms; },
    submit() { w.document.querySelector("button[type=submit]").click(); },
    hide() { visibility = "hidden"; w.document.dispatchEvent(new w.Event("visibilitychange", { bubbles: true })); },
    async sent() {
      return Promise.all(page.requests.map(async ({ via, url, data }) =>
        ({ via, url: new w.URL(url, w.location.href).href, payload: JSON.parse(await data.text()) })));
    },
  });
}

describe("the landing page as the route serves it", () => {
  test("its settings reach the beacon: at load, to the same-origin address, for the organisation, with its token, "
       + "and the rid read from the address", async () => {
    const page = await open();
    expect(page.window.PHISH_BEACON).toEqual(SETTINGS);
    expect(await page.sent()).toEqual([
      { via: "sendBeacon", url: AT, payload: { token: TOKEN, rid: RID, events: [{ type: "clicked" }] } }]);
  });

  test("the rid is never in the page: the beacon reads it from the address", async () => {
    const page = await open();
    expect(page.window.document.documentElement.outerHTML).not.toContain(RID);
    expect(page.window.PHISH_BEACON).not.toHaveProperty("rid");
    const other = await open({ address: "http://127.0.0.1:8000/sim/l?rid=Other_Rid-0123456789ab" });
    expect((await other.sent())[0].payload.rid).toBe("Other_Rid-0123456789ab");
  });

  test("a token that cannot be read is null on the page, and the beacon still says where it is", async () => {
    const page = await open({ settings: { ...SETTINGS, token: null } });
    expect((await page.sent())[0].payload).toEqual({ token: null, rid: RID, events: [{ type: "clicked" }] });
  });

  test("its form posts an empty body to the page's own address", async () => {
    const page = await open();
    const form = page.find("form");
    expect(form.method).toBe("post");
    expect(form.hasAttribute("action")).toBe(false);
    expect(form.action).toBe(ADDRESS);
    const fields = [...form.querySelectorAll("input")];
    expect(fields.map((field) => field.id)).toEqual(["email", "password"]);
    expect(fields.every((field) => !field.hasAttribute("name"))).toBe(true);
    page.type("#email", "ann@acme.example");
    page.type("#password", "correct horse 7");
    expect([...new page.window.FormData(form).entries()]).toEqual([]);
  });

  test("the beacon sees its credential fields and never what is typed in them", async () => {
    const page = await open();
    page.type("#email", "ann@acme.example");
    page.type("#password", "correct horse 7");
    page.wait(30_000);
    page.submit();
    page.hide();
    const sent = await page.sent();
    expect(sent.map((request) => request.payload.events)).toEqual([
      [{ type: "clicked" }], [{ type: "field_focus" }], [{ type: "dwell", seconds: 30 }]]);
    expect(JSON.stringify(sent)).not.toMatch(/horse|ann@acme/);
  });

  test("typing and leaving without sending: the stay with typed_no_submit, to the same address", async () => {
    const page = await open();
    page.type("#password", "correct horse 7");
    page.wait(12_000);
    page.hide();
    const sent = await page.sent();
    expect(sent.at(-1)).toEqual({ via: "sendBeacon", url: AT, payload: { token: TOKEN, rid: RID,
      events: [{ type: "dwell", seconds: 12 }, { type: "typed_no_submit" }] } });
    expect(new Set(sent.map((request) => request.url))).toEqual(new Set([AT]));
  });

  test("every script and style carries the answer's nonce, both scripts are inline, and the page names no other file",
       async () => {
    const page = await open();
    const doc = page.window.document;
    expect([...doc.querySelectorAll("script, style")].map((tag) => tag.getAttribute("nonce"))).toEqual([NONCE, NONCE, NONCE]);
    expect(doc.querySelectorAll("[src], [srcset], [href]")).toHaveLength(0);
    // the browser read the whole script as one, and nothing of it as the page
    const scripts = [...doc.querySelectorAll("script")].map((script) => script.textContent.trim());
    expect(scripts).toEqual([`window.PHISH_BEACON = ${JSON.stringify(SETTINGS)};`, SCRIPT]);
    expect(doc.body.lastElementChild.tagName).toBe("SCRIPT");
    expect(doc.body.lastElementChild.nextSibling?.textContent.trim() ?? "").toBe("");
  });
});

describe("the teaching page", () => {
  test("no script, no form, nothing sent; its style carries the nonce", async () => {
    const page = await open({ template: TEACHING });
    const doc = page.window.document;
    expect(doc.querySelector("h1").textContent).toBe("This was a phishing simulation");
    expect(doc.querySelectorAll("script, form, input")).toHaveLength(0);
    expect([...doc.querySelectorAll("style")].map((tag) => tag.getAttribute("nonce"))).toEqual([NONCE]);
    expect(page.window.PHISH_BEACON).toBeUndefined();
    expect(page.requests).toEqual([]);
  });
});
