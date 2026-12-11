// Phase 8 chat 59, second fix round - N2412 (the security review's S59-2): a set-up's yes that came after its page was
// covered for good is signed out at once (S58-2); the account now HAS two-step sign-in with recovery codes nobody saw,
// and the cover's sentence "Start again to go on." no longer says what is true. After such a yes was signed out, the
// cover says it - heard once, on its own live line; its heading and button unchanged.
// (The stage below is cover-left-late.test.js's.)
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

const LEFT_P = "It is not shown again after you have left it. Start again to go on.";
const LEFT_CODES = "It is not shown again after you have left it. Two-step sign-in was set up, but its recovery codes "
  + "were never shown: sign in again and make new ones on the Two-step sign-in page.";
// every text put into the region, one entry each - also two set in the same task (a screen reader hears each)
function changes(el) {
  const seen = [];
  new MutationObserver((records) => {
    for (const r of records) {
      if (r.type === "characterData") seen.push(r.target.textContent);
      for (const n of r.addedNodes) seen.push(n.textContent);
    }
  }).observe(el, { childList: true, characterData: true, subtree: true });
  return seen;
}

test("the set-up's yes after the return, signed out: the cover says the codes were never shown - once, its heading, "
  + "its button and its focus unchanged; Start again: the start page", async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { body: {} } });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  expect($("away-p").textContent).toBe(LEFT_P);
  const said = changes($("away-p"));
  confirm.resolve(yes());
  await wait(200);
  expect(server.sent(LOGOUT)).toHaveLength(1);
  expect($("away-p").textContent).toBe(LEFT_CODES);
  expect(said.filter((t) => t)).toEqual([LEFT_CODES]);         // emptied, then said once
  expect($("away-h").textContent).toBe(LEFT_H);
  expect($("awayAgain").textContent).toBe("Start again");
  expect($("awayAgain").classList.contains("hidden")).toBe(false);
  expect(document.activeElement).toBe($("away-h"));
  expect(shownText()).not.toContain(CODES[0]);
  await wait(60_000);
  expect($("away-p").textContent).toBe(LEFT_CODES);            // it stays
  await startAgain();
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe(START_PAGE);
});

test("... after a pagehide that led nowhere (the person still there): the same sentence at once", async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { body: {} } });
  await submit({ su: "123456" });
  left();
  await wait(600);
  expect($("away-p").textContent).toBe(LEFT_P);
  confirm.resolve(yes());
  await wait(200);
  expect(server.sent(LOGOUT)).toHaveLength(1);
  expect($("away-p").textContent).toBe(LEFT_CODES);
  expect(covered()).toBe(true);
  left();                                                       // left again, then back: still what is true
  restored();
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_CODES);
});

test("... its sign-out refused: the browser is still signed in to it - the cover keeps the set-up's sentence (the "
  + "line says the browser is signed in)", async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { status: 503, body: { detail: "Busy." } } });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  confirm.resolve(yes());
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_P);
});

test("a page shown again by a fresh start, then a set-up left: its own sentence - the codes' one is not carried over",
  async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: { body: {} } });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  confirm.resolve(yes());
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_CODES);
  server.on(SESSION, signedOut());
  await startAgain();                                           // the start page: the cover goes
  expect(covered()).toBe(false);
  server.on(LOGIN, begins("set_up"));
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
  await wait(200);
  expect(h1().textContent).toBe("Set up two-step sign-in");
  left();
  restored();
  await wait(150);
  expect($("away-p").textContent).toBe(LEFT_P);
});

test("... its sign-out answered 409 (a newer sign-in of this browser took its place): this browser is not signed in to "
  + "it either - the codes' sentence (N2540)", async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise,
                [LOGOUT]: { status: 409, body: { detail: "Another account.", code: "other_account" } } });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  confirm.resolve(yes());
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_CODES);
});
