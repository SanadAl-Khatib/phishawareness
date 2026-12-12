// Phase 8 chat 59, F58r-1 (the front ends' review of the round after Gate 2 - MEDIUM; the manager's rule for both apps):
// after a return, the line that stands where a value shown once was must reach a person who cannot see it. When the
// cover goes and the focus was lost, or sat in what was dropped, the focus goes to THAT LINE - it can take the focus
// (tabindex="-1") and is scrolled into view - not to the page's heading: a screen reader then reads it. Several dropped
// at once: the first in the page's order. The focus goes back where it was when that is still in the page.
import { employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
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
const GONE = "This was shown once and is not shown again after the page was left.";
const GONE_CODES = `${GONE} If you did not save them, make new recovery codes.`;
const GONE_KEY = `${GONE} Change authenticator app again to get a new key.`;
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const button = (text, root = document) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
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

const away = async () => {
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect(covered()).toBe(false);                              // the server's 200
};
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
const step = (next) => ({ next, email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() });
// a sign-in's set-up finished: "Save your recovery codes", the codes on screen
async function signInCodes() {
  server = portalServer({
    [SESSION]: [signedOut(), session()], ...employeePages(), [START]: { body: KEY },
    [LOGIN]: () => { document.cookie = "portal_pending_csrf=proof-1; path=/"; return { body: step("set_up") }; },
    [CONFIRM]: { body: { user: ME, signed_in_until: UNTIL, recovery_codes: CODES } },
  });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
  await submit({ su: "123456" });
  expect(document.querySelector("#view h1").textContent).toBe("Save your recovery codes");
}
// an employee signed in, on the Two-step sign-in page
async function twoStep(routes = {}, options = {}) {
  server = portalServer({ [SESSION]: session(), ...employeePages(), [TS_STATE]: { body: { recovery_codes_left: 10 } },
                          ...routes });
  page = loadPortal(options);
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const to = [...document.querySelectorAll("#view button, #sideNav button")]
    .find((b) => b.textContent.trim() === "Two-step sign-in");
  to.click();
  await wait(200);
}
function sendCode(code) {
  const f = document.querySelector("#empbody form input");
  f.value = code;
  f.focus();
  document.querySelector("#empbody form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
const lineOf = (text) => [...document.querySelectorAll("#view p")].find((p) => p.textContent === text);

test("a sign-in's recovery codes, the focus on their Copy: at the 200 the focus is on the line in their place - "
  + "scrolled into view, not the heading", async () => {
  await signInCodes();
  button("Copy").focus();
  const line = () => lineOf(GONE_CODES);
  const focus = vi.spyOn(HTMLElement.prototype, "focus");
  await away();
  expect(line()).toBeDefined();
  expect(line().getAttribute("tabindex")).toBe("-1");
  expect(document.activeElement).toBe(line());
  const at = focus.mock.contexts.lastIndexOf(line());
  expect(at).toBeGreaterThanOrEqual(0);
  expect(focus.mock.calls[at][0]?.preventScroll).toBeFalsy();  // scrolled into view
});

test("... left twice before the server answered: the line of the first return still takes the focus", async () => {
  await signInCodes();
  button("Copy").focus();
  server.on(SESSION, { status: 503, body: { detail: "Busy." } });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect(covered()).toBe(true);
  server.on(SESSION, session());
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
});

test("... the focus lost (on the body) at the leave: the line too", async () => {
  await signInCodes();
  document.activeElement.blur();
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
});

// N2407 (the review's F59r-1, MEDIUM; the eighth look's B8-LN-4): the line takes the focus whenever a value was
// dropped at this return - WHATEVER had the focus: each screen puts it outside what it drops (its heading, "I have saved
// them", the new app's form), so a focus "back where it was" left the line unheard
test("... the focus on 'I have saved them', still in the page: the line takes it (N2407)", async () => {
  await signInCodes();
  button("I have saved them").focus();
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
  expect(button("I have saved them")).toBeDefined();          // the way on stays, just after the line
});

test("... the focus where the screen put it (its heading): the line takes it (N2407)", async () => {
  await signInCodes();
  expect(document.activeElement).toBe(document.querySelector("#view h1"));
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
});

test("the Two-step page's new codes, the focus where the screen put it (its heading): the line (N2407)", async () => {
  await twoStep({ [RENEW]: { body: { recovery_codes: CODES } } });
  button("Make new recovery codes").click();
  await wait(200);
  await sendCode("123456");
  expect(document.activeElement).toBe($("ts-codes"));
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
});

test("... the focus on its 'I have saved them': the line (N2407)", async () => {
  await twoStep({ [RENEW]: { body: { recovery_codes: CODES } } });
  button("Make new recovery codes").click();
  await wait(200);
  await sendCode("123456");
  button("I have saved them").focus();
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_CODES));
});

test("the new app's key, the focus where the screen put it (the form's title): the key's line (N2407)", async () => {
  await twoStep({ [REPLACE]: { body: KEY } });
  button("Change authenticator app").click();
  await wait(200);
  await sendCode("123456");
  expect(document.activeElement).toBe($("ts-confirm-title"));
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_KEY));
});

test("... the focus in the new app's code field, a code typed: the key's line; the typed code stays (N2407)",
  async () => {
  await twoStep({ [REPLACE]: { body: KEY } });
  button("Change authenticator app").click();
  await wait(200);
  await sendCode("123456");
  $("ts-confirm").value = "65";
  $("ts-confirm").focus();
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_KEY));
  expect($("ts-confirm").value).toBe("65");
});

test("no value dropped at the return: the focus back where it was, as before", async () => {
  await twoStep();
  const to = button("Change authenticator app");
  to.focus();
  await away();
  expect(document.activeElement).toBe(to);
});

test("the Two-step page's new app key, the focus on 'Copy key': the key's line takes it", async () => {
  await twoStep({ [REPLACE]: { body: KEY } });
  button("Change authenticator app").click();
  await wait(200);
  await sendCode("123456");
  button("Copy key").focus();
  await away();
  expect(document.activeElement).toBe(lineOf(GONE_KEY));
});

test("the Two-step page's new codes, the phone's drawer open and the focus lost: into the drawer as before (the "
  + "page behind it is inert)", async () => {
  await twoStep({ [RENEW]: { body: { recovery_codes: CODES } } }, { phone: true });
  button("Make new recovery codes").click();
  await wait(200);
  await sendCode("123456");
  $("menuBtn").click();
  await wait(10);
  document.activeElement.blur();
  await away();
  expect(lineOf(GONE_CODES)).toBeDefined();
  expect($("rail").contains(document.activeElement)).toBe(true);
});

// The eighth look's B8-LA2-2: what points at the dropped value goes with it - the new app's sentence that asks to scan
// its QR code goes with the key; the rest of the form stays (a key scanned before leaving can still be finished)
test("the new app's key dropped: 'In the new app, add an account and scan this QR code.' goes with it - the rest of "
  + "the form's words stay", async () => {
  await twoStep({ [REPLACE]: { body: KEY } });
  button("Change authenticator app").click();
  await wait(200);
  await sendCode("123456");
  expect($("ts-confirm-intro").textContent).toBe("In the new app, add an account and scan this QR code. Your current "
    + "app keeps working until you finish.");
  await away();
  expect($("ts-confirm-intro").textContent).toBe("Your current app keeps working until you finish.");
  expect(document.querySelector("#view").textContent).not.toContain("QR code");
  expect(lineOf(GONE_KEY)).toBeDefined();
  expect($("ts-confirm")).not.toBeNull();                       // the field, "Use this app", "Cancel" stay
  expect(button("Use this app")).toBeDefined();
});
