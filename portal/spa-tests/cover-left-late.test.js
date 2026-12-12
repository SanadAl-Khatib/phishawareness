// Phase 8 chat 59, S58-2 (the security review of the round after Gate 2 - MEDIUM): a page left for good - the set-up of
// a sign-in, a link's page (G1b) - is never shown again by an answer that was on its way when it was left. (a) Only a
// screen of a fresh start shows it again - "Start again"'s own, or a link pasted in its place: never the server's 200,
// never a screen such an answer draws. (b) Covered for good, the page is LEFT for its answers too: a late yes of its
// set-up is signed out at once, quietly, as that account, and never drawn (FX131's rule - unwanted); a late refusal is
// not said; a link's late answers draw nothing. (c) "Start again" still takes the sign-in in the middle up where the
// server has it - the set-up with the key the server keeps.
import { deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
const INSPECT = "POST /api/portal/account/link/inspect";
const COMPLETE = "POST /api/portal/account/link/complete";
const LOGOUT = "POST /api/portal/auth/logout";
const CANCEL = "POST /api/portal/auth/login/cancel";
const EMAIL = "ann@example.test";
const ME = { id: "u1", email: EMAIL, status: "active", outstanding_count: 0, unacked_policies: 0,
             needs_inperson: false, risk: { band: "Low", hrs: 10 } };
const UNTIL = new Date(T0 + 8 * 3600_000).toISOString();
const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
               "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"],
              until: "2026-10-10T09:30:00+00:00" };
const LEFT_H = "This page was left";
const START_PAGE = "How would you like to continue?";
const LEFT_IN = "A sign-in you left went through, and signing it out again did not work: this browser is signed in "
  + "to it. Choose \"I'm an employee\" and sign out there.";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const h1 = () => document.querySelector("#view h1");
const shownText = () => document.body.textContent;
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
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(10);
}
const step = (next) => ({ next, email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() });
const begins = (next) => () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: step(next) };
};
// the server's yes to "Finish setting up": signed in - the session's cookies set, the unfinished sign-in's removed
// (routes_employee.totp_confirm) - and the recovery codes, this once
const yes = () => {
  document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  document.cookie = "portal_csrf=csrf-new; path=/";
  return { body: { user: ME, signed_in_until: UNTIL, recovery_codes: CODES } };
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
  await wait(200);
  expect(h1().textContent).toBe("Set up two-step sign-in");
  expect(shownText()).toContain(KEY.secret);
}
// a link's page (a reset), its passwords typed
async function linkPage(routes = {}) {
  server = portalServer({ [INSPECT]: { body: { email: EMAIL, purpose: "reset" } }, [LOGOUT]: { body: {} },
                          ...routes });
  page = loadPortal();
  history.replaceState(null, "", "#link=tok-1");
  page.App.boot();
  await wait(200);
  expect(h1().textContent).toBe("Choose a new password");
  return submit({ np1: "a long new password", np2: "a long new password" });
}
const startAgain = async () => {
  expect($("awayAgain").textContent).toBe("Start again");
  $("awayAgain").click();
  await wait(200);
};

describe("(a), (b) - the set-up's 'Finish setting up' answered after the return", () => {
  test("a yes: signed out at once, quietly, as that account - no codes drawn, nothing asked, still covered for good",
    async () => {
      const confirm = deferred();
      await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { body: {} } });
      await submit({ su: "123456" });
      left();
      restored();
      await wait(150);
      const asked = server.sent(SESSION).length;
      confirm.resolve(yes());
      await wait(200);
      expect(covered()).toBe(true);
      expect($("away").open).toBe(true);
      expect($("away-h").textContent).toBe(LEFT_H);
      expect(shownText()).not.toContain(CODES[0]);
      expect(h1()).toBeNull();                                  // nothing drawn into the page left
      const out = server.sent(LOGOUT);
      expect(out).toHaveLength(1);
      expect(out[0].headers["X-Portal-As"]).toBe("u1");       // as that account - never a newer sign-in here
      await wait(60_000);
      expect(server.sent(SESSION)).toHaveLength(asked);       // no watch: no session question
      expect(covered()).toBe(true);
      await startAgain();                                       // the sign-in is not in the middle any more
      expect(covered()).toBe(false);
      expect(h1().textContent).toBe(START_PAGE);
      expect(shownText()).not.toContain(CODES[0]);
    });

  test("... its sign-out refused: never drawn either - the line says this browser is signed in to it", async () => {
    const confirm = deferred();
    await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { status: 503, body: { detail: "Busy." } } });
    await submit({ su: "123456" });
    left();
    restored();
    await wait(150);
    confirm.resolve(yes());
    await wait(200);
    expect(covered()).toBe(true);
    expect(shownText()).not.toContain(CODES[0]);
    expect(h1()).toBeNull();
    expect($("left-in").textContent).toBe(LEFT_IN);            // N654's line - hidden under the cover until it goes
    await startAgain();
    expect(covered()).toBe(false);
    expect(h1().textContent).toBe(START_PAGE);
    expect($("left-in").textContent).toBe(LEFT_IN);
  });

  test("a refusal is not said; Start again takes the sign-in up where the server has it (c) - the set-up with the "
    + "server's key, and its confirm signs in", async () => {
    const confirm = deferred();
    await setUp({ [CONFIRM]: () => confirm.promise });
    await submit({ su: "123456" });
    left();
    restored();
    await wait(150);
    confirm.resolve({ status: 403, body: { detail: "That code is not right.", code: "wrong_code", tries_left: 4 } });
    await wait(200);
    expect(covered()).toBe(true);
    expect($("oops").textContent).toBe("");
    expect(shownText()).not.toContain("That code is not right");
    expect(h1()).toBeNull();
    server.on(STATE, { body: step("set_up") });
    server.on(CONFIRM, yes);
    await startAgain();
    expect(covered()).toBe(false);
    expect(h1().textContent).toBe("Set up two-step sign-in");
    expect(shownText()).toContain(KEY.secret);
    await submit({ su: "654321" });
    await wait(200);
    expect(h1().textContent).toBe("Save your recovery codes");
    expect(shownText()).toContain(CODES[0]);
    expect(covered()).toBe(false);
  });

  test("the server's yes never shows it - not even while Start again's own question is on its way", async () => {
    await setUp();
    left();
    restored();
    await wait(150);
    const state = deferred();
    server.on(STATE, () => state.promise);
    $("awayAgain").click();                                    // Start again: its question on its way
    await wait(10);
    expect(covered()).toBe(true);
    page.App.enter("employee");                                 // a session's 200 meanwhile, and its watch's
    await wait(200);
    expect(covered()).toBe(true);
    state.resolve({ body: step("set_up") });                    // Start again's own screen: it shows the page
    await wait(200);
    expect(covered()).toBe(false);
  });

  test("Start again's own answer, the page left again before it came: nothing drawn, still covered - Start again "
    + "once more brings the set-up", async () => {
    await setUp();
    left();
    restored();
    await wait(150);
    const state = deferred();
    server.on(STATE, () => state.promise);
    $("awayAgain").click();
    await wait(10);
    left();
    restored();
    await wait(150);
    state.resolve({ body: step("set_up") });
    await wait(200);
    expect(covered()).toBe(true);
    expect(h1()).toBeNull();
    expect($("away-h").textContent).toBe(LEFT_H);
    server.on(STATE, { body: step("set_up") });
    await startAgain();
    expect(covered()).toBe(false);
    expect(h1().textContent).toBe("Set up two-step sign-in");
  });

  test("a fresh start made before the page was left counts for nothing after it: no screen shows the page then",
    async () => {
      // a link's page drawn (a fresh start of its own), then left: covered for good - a sign-in form drawn under the
      // cover by any way (here the start page's choice, called as the page would) does not show it
      server = portalServer({ [INSPECT]: { body: { email: EMAIL, purpose: "reset" } }, [SESSION]: signedOut() });
      page = loadPortal();
      history.replaceState(null, "", "#link=tok-1");
      page.App.boot();
      await wait(200);
      left();
      restored();
      await wait(150);
      page.App.enter("employee");
      await wait(200);
      expect(covered()).toBe(true);
      expect($("away-h").textContent).toBe(LEFT_H);
    });

  test("a key answered after the return: neither drawn nor kept, still covered (today's guard, kept)", async () => {
    const key = deferred();
    await setUp();
    server.on(START, () => key.promise);
    // the key asked again (another sign-in asked for one: no_secret's way) - on its way as the page is left
    page.Emp.retryKey();
    left();
    restored();
    await wait(10);
    key.resolve({ body: { ...KEY, secret: "NEWK EYNE WKEY NEWK" } });
    await wait(200);
    expect(covered()).toBe(true);
    expect(shownText()).not.toContain("NEWK EYNE WKEY NEWK");
  });
});

describe("(b) - a link's page: its answers after the return draw nothing", () => {
  test("'Save my password' answered after the return: nothing drawn or said, nobody signed out, still covered",
    async () => {
      const done = deferred();
      await linkPage({ [COMPLETE]: () => done.promise });
      left();
      restored();
      await wait(150);
      done.resolve({ body: { email: EMAIL } });
      await wait(200);
      expect(covered()).toBe(true);
      expect($("away-h").textContent).toBe(LEFT_H);
      expect($("view").textContent.trim()).toBe("");
      expect(shownText()).not.toContain("Your password is set");
      expect(server.sent(LOGOUT)).toHaveLength(0);
      await startAgain();
      expect(h1().textContent).toBe(START_PAGE);
    });

  test("... its refusal answered after the return is not said", async () => {
    const done = deferred();
    await linkPage({ [COMPLETE]: () => done.promise });
    left();
    restored();
    await wait(150);
    done.resolve({ status: 422, body: { detail: { password: ["Too short."] } } });
    await wait(200);
    expect(covered()).toBe(true);
    expect($("oops").textContent).toBe("");
    expect($("view").textContent.trim()).toBe("");
  });

  test("'Save my password' whose sign-out is answered after another link was pasted draws nothing over that link",
    async () => {
      const out = deferred();
      await linkPage({ [COMPLETE]: { body: { email: EMAIL } }, [LOGOUT]: () => out.promise });
      server.on(INSPECT, { body: { email: "ben@example.test", purpose: "activation" } });
      history.replaceState(null, "", "#link=tok-2");
      window.dispatchEvent(new HashChangeEvent("hashchange"));
      await wait(200);
      expect(h1().textContent).toBe("Set up your account");
      out.resolve({ body: {} });
      await wait(200);
      expect(h1().textContent).toBe("Set up your account");
      expect(shownText()).not.toContain("Your password is set");
    });

  test("a link pasted into a page left for good is a fresh start: its own page shows (nothing of the left one), and "
    + "the sign-in in the middle is given up as any link page gives it up (FX131)", async () => {
    await setUp({ [INSPECT]: { body: { email: "ben@example.test", purpose: "activation" } },
                  [CANCEL]: { body: {} } });
    left();
    restored();
    await wait(150);
    expect($("away-h").textContent).toBe(LEFT_H);
    history.replaceState(null, "", "#link=tok-2");
    window.dispatchEvent(new HashChangeEvent("hashchange"));
    await wait(200);
    expect(covered()).toBe(false);
    expect(h1().textContent).toBe("Set up your account");
    expect(shownText()).not.toContain(KEY.secret);
    expect(server.sent(CANCEL)).toHaveLength(1);
  });
});

describe("the same after a pagehide that led nowhere (no return): covered for good, its answers are left", () => {
  test("the set-up's yes: signed out quietly, never drawn - the page stays covered; Start again: the start page",
    async () => {
      const confirm = deferred();
      await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { body: {} } });
      await submit({ su: "123456" });
      left();
      await wait(600);
      expect($("away").open).toBe(true);
      expect($("away-h").textContent).toBe(LEFT_H);
      confirm.resolve(yes());
      await wait(200);
      expect(covered()).toBe(true);
      expect(shownText()).not.toContain(CODES[0]);
      expect(server.sent(LOGOUT)).toHaveLength(1);
      await wait(60_000);
      expect(covered()).toBe(true);
      await startAgain();
      expect(covered()).toBe(false);
      expect(h1().textContent).toBe(START_PAGE);
      expect(shownText()).not.toContain(KEY.secret);
    });

  test("its key answered after such a pagehide is not drawn", async () => {
    const key = deferred();
    await setUp();
    server.on(START, () => key.promise);
    page.Emp.retryKey();
    left();
    await wait(600);
    key.resolve({ body: { ...KEY, secret: "NEWK EYNE WKEY NEWK" } });
    await wait(200);
    expect(covered()).toBe(true);
    expect(shownText()).not.toContain("NEWK EYNE WKEY NEWK");
  });

  test("a link's check answered after such a pagehide draws nothing and shows nothing", async () => {
    const pending = deferred();
    server = portalServer({ [INSPECT]: () => pending.promise });
    page = loadPortal();
    history.replaceState(null, "", "#link=tok-1");
    page.App.boot();
    await wait(10);
    left();
    await wait(600);
    expect($("away-h").textContent).toBe(LEFT_H);
    pending.resolve({ body: { email: EMAIL, purpose: "activation" } });
    await wait(200);
    expect(covered()).toBe(true);
    expect($("np1")).toBeNull();
  });

  test("a link's 'Save my password' answered after such a pagehide: nothing drawn, still covered", async () => {
    const done = deferred();
    await linkPage({ [COMPLETE]: () => done.promise });
    left();
    await wait(600);
    done.resolve({ body: { email: EMAIL } });
    await wait(200);
    expect(covered()).toBe(true);
    expect(shownText()).not.toContain("Your password is set");
    expect(server.sent(LOGOUT)).toHaveLength(0);
  });
});
