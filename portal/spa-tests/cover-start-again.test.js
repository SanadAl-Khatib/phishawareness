// Phase 8 chat 59, F58r-5 (the front ends' review of the round after Gate 2, low): "Start again" on a page left for good
// says that it works, once - as "Try again" does: the cover's heading takes the focus, the button goes, the cover's own
// line says "Checking your sign-in..." (the status line is hidden under the cover); a press while one is on its way
// does nothing. No answer within 10 seconds: the page's own words come back with "Start again" - the person is never
// left without a button; a press then leaves the first question (its answer, coming later, draws nothing).
import { NETWORK, deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal,
         wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const START = "POST /api/portal/auth/totp/start";
const EMAIL = "ann@example.test";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"],
              until: "2026-10-10T09:30:00+00:00" };
const LEFT_H = "This page was left";
const LEFT_P = "It is not shown again after you have left it. Start again to go on.";
const CHECKING = "Checking your sign-in...";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const h1 = () => document.querySelector("#view h1");
const hidden = (el) => el.classList.contains("hidden");
let server;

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

const step = (next) => ({ next, email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() });
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
// the set-up of a sign-in, left and come back to: "This page was left"
async function leftSetUp() {
  server = portalServer({
    [SESSION]: [signedOut(), session()], [START]: { body: KEY }, ...employeePages(),
    [LOGIN]: () => { document.cookie = "portal_pending_csrf=proof-1; path=/"; return { body: step("set_up") }; },
  });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(150);
  expect($("away-h").textContent).toBe(LEFT_H);
  return page;
}
// Start again's question, held: each waits until the test answers it
function held() {
  const waiting = [];
  server.on(STATE, () => { const d = deferred(); waiting.push(d); return d.promise; });
  return waiting;
}

test("pressed: the heading takes the focus, the button goes, the cover says it is checking - a second press asks "
  + "nothing more; the answer draws the set-up and the cover goes", async () => {
  await leftSetUp();
  const waiting = held();
  $("awayAgain").focus();
  $("awayAgain").click();
  await wait(150);
  expect(document.activeElement).toBe($("away-h"));
  expect(hidden($("awayAgain"))).toBe(true);
  expect($("away-p").textContent).toBe(CHECKING);
  expect($("away-h").textContent).toBe(LEFT_H);
  expect(covered()).toBe(true);
  $("awayAgain").click();                                     // a press while it is on its way
  await wait(150);
  expect(waiting).toHaveLength(1);
  waiting[0].resolve({ body: step("set_up") });
  await wait(200);
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe("Set up two-step sign-in");
  expect(document.querySelectorAll("#view h1")).toHaveLength(1);
});

test("no answer within 10 seconds: the page's words and Start again are back; a press leaves the first question - "
  + "its answer, coming later, draws nothing - and the second's answer shows the set-up", async () => {
  await leftSetUp();
  const waiting = held();
  $("awayAgain").click();
  await wait(9_000);
  expect(hidden($("awayAgain"))).toBe(true);
  await wait(1_200);
  expect(hidden($("awayAgain"))).toBe(false);
  expect($("awayAgain").textContent).toBe("Start again");
  expect($("away-p").textContent).toBe(LEFT_P);
  expect(covered()).toBe(true);
  $("awayAgain").click();
  await wait(150);
  expect(waiting).toHaveLength(2);
  waiting[0].resolve({ body: step("code") });                 // the first question's answer, late: not drawn
  await wait(200);
  expect(covered()).toBe(true);
  expect(h1()).toBeNull();
  waiting[1].resolve({ body: step("set_up") });
  await wait(200);
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe("Set up two-step sign-in");
});

test("the server not reached: the card 'Your sign-in could not be checked', its buttons, the cover gone", async () => {
  await leftSetUp();
  server.on(STATE, NETWORK);
  $("awayAgain").click();
  await wait(200);
  expect(covered()).toBe(false);
  expect(h1().textContent).toBe("Your sign-in could not be checked");
});
