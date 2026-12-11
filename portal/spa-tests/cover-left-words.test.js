// Phase 8 chat 59, N2402 (the manager's words for both apps; the front ends' review F58r-8): "This page was left" says
// how to go on by the kind of page left - "Start again" stays its button. The set-up of a sign-in: unchanged ("Start
// again to go on." - Start again brings it back). A link's page: "To go on, open the link in your e-mail again." - Start
// again leads to the start page, not on to the password; the way on is the e-mail's link.
import { employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const START = "POST /api/portal/auth/totp/start";
const INSPECT = "POST /api/portal/account/link/inspect";
const EMAIL = "ann@example.test";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"],
              until: "2026-10-10T09:30:00+00:00" };
const LEFT_H = "This page was left";
const SET_UP_SAID = "It is not shown again after you have left it. Start again to go on.";
const LINK_SAID = "It is not shown again after you have left it. To go on, open the link in your e-mail again.";
const $ = (id) => document.getElementById(id);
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
const left = () => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
const restored = () => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
async function linkPage(inspect = { body: { email: EMAIL, purpose: "reset" } }) {
  server = portalServer({ [INSPECT]: inspect });
  const page = loadPortal();
  history.replaceState(null, "", "#link=tok-1");
  page.App.boot();
  await wait(200);
  return page;
}
const words = () => [$("away-h").textContent, $("away-p").textContent, $("awayAgain").textContent];

test("a link's page left: cached with the link's sentence; back, it says to open the link in the e-mail again - its "
  + "heading and Start again as before", async () => {
  await linkPage();
  expect(document.querySelector("#view h1").textContent).toBe("Choose a new password");
  left();
  expect(words()).toEqual([LEFT_H, LINK_SAID, "Start again"]);        // set at pagehide, not drawn yet
  restored();
  await wait(150);
  expect(words()).toEqual([LEFT_H, LINK_SAID, "Start again"]);
  expect($("awayAgain").classList.contains("hidden")).toBe(false);
});

test("... its check still on its way: the same sentence", async () => {
  await linkPage(() => new Promise(() => {}));
  left();
  restored();
  await wait(150);
  expect(words()).toEqual([LEFT_H, LINK_SAID, "Start again"]);
});

test("... a pagehide that led nowhere: in half a second the same sentence", async () => {
  await linkPage();
  left();
  await wait(600);
  expect($("away").open).toBe(true);
  expect(words()).toEqual([LEFT_H, LINK_SAID, "Start again"]);
});

test("the set-up of a sign-in keeps its sentence", async () => {
  server = portalServer({
    [SESSION]: [signedOut(), session()], [START]: { body: KEY }, ...employeePages(),
    [LOGIN]: () => {
      document.cookie = "portal_pending_csrf=proof-1; path=/";
      return { body: { next: "set_up", email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() } };
    },
  });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
  left();
  restored();
  await wait(150);
  expect(words()).toEqual([LEFT_H, SET_UP_SAID, "Start again"]);
});

test("a link pasted over a set-up left for good, then left itself: the link's sentence", async () => {
  server = portalServer({
    [SESSION]: [signedOut(), session()], [START]: { body: KEY }, ...employeePages(),
    [LOGIN]: () => {
      document.cookie = "portal_pending_csrf=proof-1; path=/";
      return { body: { next: "set_up", email: EMAIL, expires_at: new Date(T0 + 30 * 60_000).toISOString() } };
    },
    [INSPECT]: { body: { email: EMAIL, purpose: "reset" } },
    "POST /api/portal/auth/login/cancel": { body: {} },
  });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
  left();
  restored();
  await wait(150);
  history.replaceState(null, "", "#link=tok-2");
  window.dispatchEvent(new HashChangeEvent("hashchange"));
  await wait(200);
  expect(document.querySelector("#view h1").textContent).toBe("Choose a new password");
  left();
  restored();
  await wait(150);
  expect(words()).toEqual([LEFT_H, LINK_SAID, "Start again"]);
});
