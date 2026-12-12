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
import { NETWORK, deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait }
  from "./harness.js";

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

// N2419 (the manager's call - the security review's S59b-3 with the fronts' F59b-4): when that quiet sign-out does not
// work - refused or not answered - the browser is still signed in to the account; the page's own line (#left-in) says
// so, but it is hidden under the cover. The cover says it too, with the codes' sentence, heard once, until a later try
// works - then the codes' sentence alone (N2412's), once. #left-in stays as it is, for the page under the cover.
const LEFT_CODES_IN = "It is not shown again after you have left it. Two-step sign-in was set up, but its recovery "
  + "codes were never shown, and signing it out again did not work: this browser is still signed in to that account. "
  + "Sign in again, make new ones on the Two-step sign-in page, then sign out.";
const LEFT_LINK = "It is not shown again after you have left it. To go on, open the link in your e-mail again.";
const BUSY = { status: 503, body: { detail: "Busy." } };
// the set-up's yes heard after the return, its first sign-out answered `failure`
async function refusedYes(failure, routes = {}) {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: failure, ...routes });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  expect($("away-p").textContent).toBe(LEFT_P);
  const said = changes($("away-p"));
  confirm.resolve(yes());
  await wait(200);
  return said;
}

test.each([
  ["refused (503)", BUSY],
  ["not answered (no connection)", NETWORK],
])("... its sign-out %s: the browser is still signed in to it - the cover says so with the codes' sentence, once, its "
  + "heading, button and focus unchanged; the page's own line says it too, under the cover (N2419)", async (_, failure) => {
  const said = await refusedYes(failure);
  expect(server.sent(LOGOUT)).toHaveLength(1);
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);
  expect(said.filter((t) => t)).toEqual([LEFT_CODES_IN]);      // emptied, then said once
  expect($("away-h").textContent).toBe(LEFT_H);
  expect($("awayAgain").textContent).toBe("Start again");
  expect($("awayAgain").classList.contains("hidden")).toBe(false);
  expect(document.activeElement).toBe($("away-h"));
  expect($("left-in").textContent).toBe(LEFT_IN);              // N654's line, as before - for the page under the cover
  expect(covered()).toBe(true);
  expect(shownText()).not.toContain(CODES[0]);
  await wait(5_000);
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);         // it stays while the sign-out has not worked
  left();                                                       // left again, then back: still what is true
  restored();
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);
  await startAgain();                                           // the start page, the line there says it (N654)
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe(START_PAGE);
  expect($("left-in").textContent).toBe(LEFT_IN);
});

test.each([
  ["signs it out", { body: {} }],
  ["is answered 409 (a newer sign-in of this browser took its place)",
   { status: 409, body: { detail: "Another account.", code: "other_account" } }],
])("... a later try %s: the cover's sentence becomes the codes' one alone - once, the heading's focus kept (N2419)",
  async (_, later) => {
  await refusedYes([BUSY, later]);
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);
  const said = changes($("away-p"));
  await wait(10_000);                                           // N654's first try again, 10 seconds later
  expect(server.sent(LOGOUT)).toHaveLength(2);
  expect(server.sent(LOGOUT)[1].headers["X-Portal-As"]).toBe("u1");
  expect($("away-p").textContent).toBe(LEFT_CODES);
  expect(said.filter((t) => t)).toEqual([LEFT_CODES]);
  expect($("left-in").textContent).toBe("");
  expect($("away-h").textContent).toBe(LEFT_H);
  expect(document.activeElement).toBe($("away-h"));
  await wait(60_000);
  expect(server.sent(LOGOUT)).toHaveLength(2);                  // nothing more tried
  expect($("away-p").textContent).toBe(LEFT_CODES);
  await startAgain();
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe(START_PAGE);
});

test("... its session is not this browser's any more when it is tried again (signed out elsewhere: its cookie gone): "
  + "nothing sent - the codes' sentence alone (N2419)", async () => {
  await refusedYes(BUSY);
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);
  document.cookie = "portal_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  await wait(10_000);
  expect(server.sent(LOGOUT)).toHaveLength(1);
  expect($("away-p").textContent).toBe(LEFT_CODES);
  expect($("left-in").textContent).toBe("");
});

test("... a link pasted meanwhile and its page left in turn: a later try that works says nothing on THAT cover - the "
  + "set-up's sentence is never carried to another page's cover (N2419)", async () => {
  await refusedYes(BUSY, { [INSPECT]: { body: { email: EMAIL, purpose: "reset" } }, [CANCEL]: { body: {} } });
  expect($("away-p").textContent).toBe(LEFT_CODES_IN);
  history.replaceState(null, "", "#link=tok-1");               // pasted into the covered page
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  await wait(200);
  expect(covered()).toBe(false);                               // the link's own page took the cover away
  expect(h1().textContent).toBe("Choose a new password");
  left();
  restored();
  await wait(150);
  expect($("away-p").textContent).toBe(LEFT_LINK);
  const said = changes($("away-p"));
  server.on(LOGOUT, { body: {} });
  await wait(10_000);                                           // the set-up's sign-out tried again: it works
  expect(server.sent(LOGOUT)).toHaveLength(2);
  expect($("left-in").textContent).toBe("");
  expect($("away-p").textContent).toBe(LEFT_LINK);
  expect(said).toEqual([]);
});

test("... no session cookie of it in this browser when its yes came (the page's own rule: no session of it here, "
  + "nothing to try again): the codes' sentence (N2620)", async () => {
  const confirm = deferred();
  await setUp({ [CONFIRM]: () => confirm.promise, [LOGOUT]: BUSY });
  await submit({ su: "123456" });
  left();
  restored();
  await wait(150);
  confirm.resolve((() => {
    document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    document.cookie = "portal_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    return { body: { user: ME, signed_in_until: UNTIL, recovery_codes: CODES } };
  })());
  await wait(200);
  expect($("away-p").textContent).toBe(LEFT_CODES);
  expect($("left-in").textContent).toBe("");
  await wait(10_000);
  expect(server.sent(LOGOUT)).toHaveLength(1);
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
