// Phase 8, the fix round of the re-review, item 7 (what D7 left of the portal plan's item 16, no decision of the
// user's needed - D7's lead N1607 and the code review's note under C-3): a link page that takes the tab over a
// sign-in whose step is ON ITS WAY gave that sign-in up nowhere - the step was left to its answer (FX131: a yes is
// signed out at once), but a late refusal (a wrong code), the set-up's key, or the answer to "where is my sign-in"
// read after a reload (resume) left the unfinished sign-in in the browser: a reload within its 5 minutes took it up
// again at "Enter your code - Signing in as ...", under whoever sat there. Now such a sign-in is given up when its
// step answers - quietly, kept as left until the give-up is heard (16 (e)) - unless the answer says it is over.
import { createHash } from "node:crypto";
import process from "node:process";
import { deferred, employeePages, loadPortal, portalServer, region, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
const STATE = "GET /api/portal/auth/login/state";
const CANCEL = "POST /api/portal/auth/login/cancel";
const INSPECT = "POST /api/portal/account/link/inspect";
const EMAIL = "ann@example.test";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const STEP = (next) => ({ next, email: EMAIL, expires_at: "2026-11-19T09:05:00+00:00" });
const WRONG = { status: 401, body: { detail: "That code is not right. Type the code your authenticator app shows now.",
                                     code: "wrong_code", tries_left: 4 } };
const ENDED = { status: 401, body: { detail: "This sign-in has ended - sign in again with your password.",
                                     code: "start_again" } };
const LINK_FORM = "Choose a new password";
const KEPT = "portal_left_sign_ins";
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
  window.location.hash = "";
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const sha = (value) => createHash("sha256").update(value, "utf8").digest("hex");
const kept = () => JSON.parse(sessionStorage.getItem(KEPT) || "null");
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
const begins = (next) => () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: STEP(next) };
};
const cancelled = () => {
  document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  return { body: { status: "cancelled" } };
};
async function form(routes) {
  server = portalServer({ [EMP_SESSION]: signedOut(), ...employeePages(),
                          [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
async function linkOpened() {
  window.location.hash = "#link=tok-123";
  await wait(200);
  expect(h1()).toBe(LINK_FORM);
}
// a reload of this tab: its sessionStorage and the browser's pending cookie stay
async function reload(more = {}) {
  const pending = document.cookie.split("; ").find((c) => c.startsWith("portal_pending_csrf="));
  vi.clearAllTimers();
  window.location.hash = "";
  server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: { body: STEP("code") }, ...more });
  page = loadPortal({ sameTab: true, cookies: pending ? { portal_pending_csrf: pending.split("=")[1] } : {} });
  page.App.boot();
  await wait(400);
}

describe("a link page over a sign-in whose step is on its way: given up when the step answers", () => {
  test("a code refused late (a wrong code): given up, quietly - heard: nothing kept, the link's form stands",
    async () => {
      const held = deferred();
      await form({ [LOGIN]: begins("code"), [CODE]: () => held.promise, [CANCEL]: cancelled });
      await submit({ le: EMAIL, lp: "a long passphrase here" });
      await submit({ cs: "000000" });                                   // the code on its way
      await linkOpened();
      expect(server.sent(CANCEL)).toHaveLength(0);                      // left to its answer (FX131)
      held.resolve(WRONG);
      await wait(400);
      expect(server.sent(CANCEL)).toHaveLength(1);
      expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
      expect(h1()).toBe(LINK_FORM);
      expect(region("oops")).toBe("");                                  // nothing said over the form
      expect(kept()).toBeNull();
    });

  test("... its give-up not heard: kept as left - a reload does not take it up", async () => {
    const held = deferred();
    await form({ [LOGIN]: begins("code"), [CODE]: () => held.promise, [CANCEL]: { status: 503, body: { detail: "Busy." } } });
    await submit({ le: EMAIL, lp: "a long passphrase here" });
    await submit({ cs: "000000" });
    await linkOpened();
    held.resolve(WRONG);
    await wait(400);
    expect(kept()).toEqual([sha("proof-1")]);
    await reload({ [CANCEL]: cancelled });
    expect(server.sent(STATE)).toEqual([]);                             // not taken up (was: "Enter your code")
    expect(h1()).toBe("How would you like to continue?");
  });

  test("... and in this same page it is no sign-in to take up: I'm an employee shows the sign-in form", async () => {
    const held = deferred();
    await form({ [LOGIN]: begins("code"), [CODE]: () => held.promise, [CANCEL]: { status: 503, body: { detail: "Busy." } },
                 [STATE]: { body: STEP("code") } });
    await submit({ le: EMAIL, lp: "a long passphrase here" });
    await submit({ cs: "000000" });
    await linkOpened();
    held.resolve(WRONG);
    await wait(400);
    page.App.landing();
    page.App.enter("employee");
    await wait(200);
    expect(h1()).toBe("Sign in");                                       // not "Enter your code"
    expect(server.sent(STATE)).toEqual([]);
  });

  test("a refusal that says the sign-in is over (it ended): nothing to give up", async () => {
    const held = deferred();
    await form({ [LOGIN]: begins("code"), [CODE]: () => held.promise });
    await submit({ le: EMAIL, lp: "a long passphrase here" });
    await submit({ cs: "000000" });
    await linkOpened();
    held.resolve(ENDED);
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
    expect(kept()).toBeNull();
  });

  test("the set-up's key read on its way: given up when it answers", async () => {
    const held = deferred();
    await form({ [LOGIN]: begins("set_up"), [START]: () => held.promise, [CANCEL]: cancelled });
    await submit({ le: EMAIL, lp: "a long passphrase here" });
    expect(h1()).toBe("Set up two-step sign-in");                        // its key on its way
    await linkOpened();
    held.resolve({ body: KEY });
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(document.body.textContent).not.toContain("JBSW");              // never drawn
  });

  test("a set-up's code refused late (a wrong code): given up", async () => {
    const held = deferred();
    await form({ [LOGIN]: begins("set_up"), [START]: { body: KEY }, [CONFIRM]: () => held.promise, [CANCEL]: cancelled });
    await submit({ le: EMAIL, lp: "a long passphrase here" });
    await submit({ su: "000000" });
    await linkOpened();
    held.resolve(WRONG);
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
  });

  test("a reload in the middle of a sign-in, its read on its way and refused (a busy server): given up too",
    async () => {
      const held = deferred();
      server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: () => held.promise, [CANCEL]: cancelled,
                              [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } } });
      page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-1" } });
      page.App.boot();
      await wait(200);
      await linkOpened();
      held.resolve({ status: 503, body: { detail: "Busy." } });
      await wait(400);
      expect(server.sent(CANCEL)).toHaveLength(1);
      expect(h1()).toBe(LINK_FORM);
    });

  test("the card of a sign-in that could not be checked (nothing on its way): given up at once, as a code step",
    async () => {
      server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: { status: 503, body: { detail: "Busy." } },
                              [CANCEL]: cancelled,
                              [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } } });
      page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-1" } });
      page.App.boot();
      await wait(200);
      expect(h1()).toBe("Your sign-in could not be checked");
      await linkOpened();
      expect(server.sent(CANCEL)).toHaveLength(1);
      expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    });

  test("a reload in the middle of a sign-in, its read on its way: the browser's sign-in given up when it answers",
    async () => {
      const held = deferred();
      server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: () => held.promise, [CANCEL]: cancelled,
                              [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } } });
      page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-1" } });
      page.App.boot();                                                  // resume: its read on its way
      await wait(200);
      await linkOpened();
      held.resolve({ body: STEP("code") });
      await wait(400);
      expect(server.sent(CANCEL)).toHaveLength(1);
      expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
      expect(h1()).toBe(LINK_FORM);
    });
});
