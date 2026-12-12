// Phase 8, Gate 2's G1, part 3 - G1b, the values shown once (plan_p8_g1.md section 7, its second part: the security
// review's changes 4 and 5, the manager's N2306 and N2310): an authenticator's key and its QR code, recovery codes, a
// link's token and the passwords typed on its page are never shown again after a return from the back-forward cache,
// whatever the server answers - they are dropped AT THE RETURN (pageshow with `persisted`), not at pagehide (a pagehide
// that led nowhere must not take a key from a person who only went to their authenticator app). A screen of a sign-in
// not finished, or a link's page, is covered at pagehide and never shown again: "This page was left", Start again. A
// signed-in page loses only the value: one line in its place, the rest as any signed-in page (the server's 200).
import { deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
const INSPECT = "POST /api/portal/account/link/inspect";
const TS_STATE = "GET /api/portal/two-step";
const RENEW = "POST /api/portal/two-step/recovery-codes";
const REPLACE = "POST /api/portal/two-step/replace/start";
const EMAIL = "ann@example.test";
const ME = { id: "u1", email: EMAIL, status: "active", outstanding_count: 0, unacked_policies: 0,
             needs_inperson: false, risk: { band: "Low", hrs: 10 } };
const UNTIL = new Date(T0 + 8 * 3600_000).toISOString();
const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
               "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"],
              until: "2026-10-10T09:30:00+00:00" };
const LEFT_H = "This page was left";
const LEFT_P = "It is not shown again after you have left it. Start again to go on.";
const GONE = "This was shown once and is not shown again after the page was left.";
const GONE_CODES = `${GONE} If you did not save them, make new recovery codes.`;      // the console's words
const GONE_KEY = `${GONE} Change authenticator app again to get a new key.`;
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const h1 = () => document.querySelector("#view h1");
const h2 = () => document.querySelector("#empbody h2");
const button = (text) => [...document.querySelectorAll("#view button, #sideNav button")]
  .find((b) => b.textContent.trim() === text);
const shownText = () => document.body.textContent;
// what the page holds at the moment the cover goes (the manager's rule for G1b: only once a screen without the value
// is drawn in its place)
function atUncover() {
  const html = document.documentElement, seen = [];
  html.removeAttribute = function removeAttribute(name) {
    if (name === "data-away" && $("view")) seen.push($("view").textContent.replace(/\s+/g, " ").trim());
    return Element.prototype.removeAttribute.call(this, name);
  };
  return seen;
}
afterEach(() => { delete document.documentElement.removeAttribute; });
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const left = () => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
const restored = () => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
const tap = async (text) => {
  const b = button(text);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();
  b.click();
  await wait(200);
};
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
const step = (next) => ({ next, email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() });
const begins = (next) => () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: step(next) };
};
// an employee whose account has no authenticator yet: the set-up, its key on screen
async function setUp(routes = {}) {
  server = portalServer({ [SESSION]: [signedOut(), session()], [LOGIN]: begins("set_up"), [START]: { body: KEY },
                          ...employeePages(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
  expect(h1().textContent).toBe("Set up two-step sign-in");
  expect(shownText()).toContain(KEY.secret);
}
// an employee signed in, on the Two-step sign-in page
async function twoStep(routes = {}) {
  server = portalServer({ [SESSION]: session(), ...employeePages(), [TS_STATE]: { body: { recovery_codes_left: 10 } },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Two-step sign-in");
}
function sendCode(code) {
  const f = document.querySelector("#empbody form input");
  f.value = code;
  f.focus();
  document.querySelector("#empbody form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe("a sign-in not finished, and a link's page: covered at pagehide, never shown again", () => {
  test("the set-up: back from the cache its key is gone - nothing asked, nothing shown; Start again takes the sign-in "
    + "up again, with the key the server still keeps", async () => {
    await setUp();
    const sent = server.requests.length;
    left();
    restored();
    await wait(150);
    expect(covered()).toBe(true);
    expect($("away").open).toBe(true);
    expect($("away-h").textContent).toBe(LEFT_H);
    expect($("away-p").textContent).toBe(LEFT_P);
    expect($("awayAgain").textContent).toBe("Start again");
    expect($("awayAgain").classList.contains("hidden")).toBe(false);
    expect(document.activeElement).toBe($("away-h"));
    expect(shownText()).not.toContain(KEY.secret);              // gone from the page, at the return
    expect(document.querySelector("svg.qr")).toBeNull();
    await wait(60_000);
    expect(server.requests.length).toBe(sent);                 // nothing can confirm it: nothing is asked
    expect(covered()).toBe(true);
    server.on(STATE, { body: step("set_up") });
    const seen = atUncover();
    $("awayAgain").click();
    await wait(200);
    expect(covered()).toBe(false);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toContain("Set up two-step sign-in");      // drawn first, then the cover went
    expect(h1().textContent).toBe("Set up two-step sign-in");
    expect(shownText()).toContain(KEY.secret);                 // a fresh start: the server's key, while it lives
  });

  test("... a pagehide that led nowhere: in half a second the cover says so and stays - the key is not taken from the "
    + "page (it goes at a return)", async () => {
    await setUp();
    left();
    expect($("away-h").textContent).toBe(LEFT_H);              // its words at once - the page is cached with them
    expect($("away-p").textContent).toBe(LEFT_P);
    expect($("awayAgain").classList.contains("hidden")).toBe(false);
    expect($("away").open).toBe(true);                         // raised at the pagehide (N2416)
    expect(document.activeElement).toBe($("away-h"));
    await wait(600);
    expect(covered()).toBe(true);
    expect($("away").open).toBe(true);
    expect($("away-p").textContent).toBe(LEFT_P);
    expect(document.querySelector("svg.qr")).not.toBeNull();
    await wait(60_000);
    expect(covered()).toBe(true);
    const pending = deferred();
    server.on(STATE, () => pending.promise);
    $("awayAgain").click();                                    // Start again: the old page goes, under the cover
    await wait(10);
    expect(covered()).toBe(true);                              // until the sign-in's screen is drawn in its place
    expect(document.querySelector("svg.qr")).toBeNull();
    expect(shownText()).not.toContain(KEY.secret);
    pending.resolve({ body: step("set_up") });
    await wait(200);
    expect(covered()).toBe(false);
    expect(h1().textContent).toBe("Set up two-step sign-in");
  });

  test("... a key that comes after the return is neither drawn nor kept", async () => {
    const key = deferred();
    server = portalServer({ [SESSION]: [signedOut(), session()], [LOGIN]: begins("set_up"), [START]: () => key.promise,
                            ...employeePages() });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await submit({ le: EMAIL, lp: "correct horse battery staple" });
    expect(h1().textContent).toBe("Set up two-step sign-in");    // its key still on its way
    left();
    restored();
    await wait(10);
    key.resolve({ body: KEY });
    await wait(200);
    expect(shownText()).not.toContain(KEY.secret);
    const copied = vi.fn(async () => {});
    navigator.clipboard = { writeText: copied };
    await page.Emp.copyKey();
    expect(copied).not.toHaveBeenCalled();
    delete navigator.clipboard;
  });

  test("a link's page: back from the cache its passwords typed are gone; Start again gives the start page", async () => {
    server = portalServer({ [INSPECT]: { body: { email: EMAIL, purpose: "activation" } } });
    page = loadPortal();
    history.replaceState(null, "", "#link=tok-1");
    page.App.boot();
    await wait(200);
    expect(h1().textContent).toBe("Set up your account");
    $("np1").value = "a typed password";
    $("np2").value = "a typed password";
    left();
    restored();
    await wait(150);
    expect(covered()).toBe(true);
    expect($("away-h").textContent).toBe(LEFT_H);
    expect($("np1")).toBeNull();
    const seen = atUncover();
    $("awayAgain").click();
    await wait(200);
    expect(covered()).toBe(false);
    expect(seen).toHaveLength(1);
    expect(seen[0]).toContain("How would you like to continue?");   // the start page drawn first, then no cover
    expect(h1().textContent).toBe("How would you like to continue?");
    expect(document.activeElement).toBe(h1());
  });

  test("... its check answered after the return draws nothing: its token is gone", async () => {
    const pending = deferred();
    server = portalServer({ [INSPECT]: () => pending.promise });
    page = loadPortal();
    history.replaceState(null, "", "#link=tok-1");
    page.App.boot();
    await wait(10);
    left();
    restored();
    await wait(10);
    pending.resolve({ body: { email: EMAIL, purpose: "activation" } });
    await wait(200);
    expect(covered()).toBe(true);
    expect($("np1")).toBeNull();
    expect($("view").textContent).not.toContain(EMAIL);
  });
});

describe("a signed-in page: the value alone is dropped at the return, a line in its place", () => {
  test("a sign-in's recovery codes: gone, the line says how to get new ones; the server's 200 shows the rest",
    async () => {
      await setUp({ [CONFIRM]: { body: { user: ME, signed_in_until: UNTIL, recovery_codes: CODES } } });
      await submit({ su: "123456" });
      expect(h1().textContent).toBe("Save your recovery codes");
      expect(shownText()).toContain(CODES[0]);
      left();
      restored();
      await wait(200);
      expect(covered()).toBe(false);
      expect(shownText()).not.toContain(CODES[0]);
      expect(document.querySelector("#view ul.codes")).toBeNull();
      expect(button("Copy")).toBeUndefined();
      expect(button("Download as a text file")).toBeUndefined();
      expect($("view").textContent).toContain(GONE_CODES);
      expect(button("I have saved them")).toBeDefined();
    });

  test("new recovery codes on the Two-step page: gone, the line in their place - and the page is held no longer",
    async () => {
      await twoStep({ [RENEW]: { body: { recovery_codes: CODES } } });
      await tap("Make new recovery codes");
      await sendCode("123456");
      expect(h2().textContent).toBe("Save your new recovery codes");
      left();
      restored();
      await wait(200);
      expect(covered()).toBe(false);
      expect(shownText()).not.toContain(CODES[0]);
      expect($("empbody").textContent).toContain(GONE_CODES);
      await tap("Policies");
      expect($("oops").textContent).toBe("");                  // not "Save your new recovery codes first"
      expect(h1().textContent).not.toBe("Two-step sign-in");
    });

  test("the new app's key on the Two-step page: gone, the line in its place; its field kept", async () => {
    await twoStep({ [REPLACE]: { body: KEY } });
    await tap("Change authenticator app");
    await sendCode("123456");
    expect(h2().textContent).toBe("Add the new app");
    expect(shownText()).toContain(KEY.secret);
    left();
    restored();
    await wait(200);
    expect(covered()).toBe(false);
    expect(document.querySelector("#view svg.qr")).toBeNull();
    expect(shownText()).not.toContain(KEY.secret);
    expect($("empbody").textContent).toContain(GONE_KEY);
    expect($("ts-confirm")).not.toBeNull();                   // a new app that has the key can still finish
    await tap("Policies");                                     // held no longer: the page changes
    expect($("oops").textContent).toBe("");                  // not "Finish adding the new app, or ..."
    expect(h1().textContent).not.toBe("Two-step sign-in");
    await tap("Two-step sign-in");                             // its change given up, as any page change does
    expect(button("Change authenticator app")).toBeDefined();
    expect(shownText()).not.toContain(KEY.secret);
  });

  test("a pagehide that led nowhere takes nothing: the 200 shows the page with its codes", async () => {
    await twoStep({ [RENEW]: { body: { recovery_codes: CODES } } });
    await tap("Make new recovery codes");
    await sendCode("123456");
    left();
    await wait(600);
    expect(covered()).toBe(false);
    expect(shownText()).toContain(CODES[0]);
  });
});
