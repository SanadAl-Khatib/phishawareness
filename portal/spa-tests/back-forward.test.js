// Phase 8, RS5 (the security review): a tab restored from the back-forward cache - the browser kept the page whole
// while the person was on another site - or shown again asks about its sign-in at once, as the console does when it
// is shown (sessionWatch.js). It went by its timer only, up to a minute: a sign-out in another tab, or the sign-in's
// end meanwhile, left the account's pages on the screen for whoever pressed Back. While the code question waits,
// a tab shown again asks its paused read again instead (FX16, shownAgain) - nothing more.
import { employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const heading = () => document.querySelector("#view h1");
const asked = () => server.sent(SESSION).length;
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(routes = {}) {
  server = portalServer({ [SESSION]: session(), ...employeePages(), ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return page;
}
function restored(persisted = true) {
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted }));
}
function shown(state = "visible") {
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
}

test("restored from the back-forward cache, it asks at once - signed out meanwhile, it says so at once", async () => {
  await employee({ "POST /api/portal/auth/logout": { status: 204 } });  // the signed-out screen clears the cookies
  expect(heading().textContent).toBe("My training");
  const before = asked();
  server.on(SESSION, signedOut());
  restored();
  await wait(200);                                                  // far less than the timer's minute
  expect(asked()).toBe(before + 1);
  expect(heading().textContent).toBe("You are signed out");
});

test("a page shown for the first time is no restore: nothing more is asked", async () => {
  await employee();
  const before = asked();
  restored(false);
  await wait(200);
  expect(asked()).toBe(before);
});

test("shown again it asks at once too; hidden, nothing", async () => {
  await employee();
  const before = asked();
  shown("hidden");
  await wait(200);
  expect(asked()).toBe(before);
  shown();
  await wait(200);
  expect(asked()).toBe(before + 1);
  expect(heading().textContent).toBe("My training");                // still signed in: the page stays
});

test("with no sign-in on the screen, nothing is asked", async () => {
  server = portalServer({});
  const page = loadPortal();
  page.App.boot();
  await wait(200);
  restored();
  shown();
  await wait(200);
  expect(server.requests).toEqual([]);
});

test("while the code question waits, the tab shown asks its paused read again - and nothing more", async () => {
  const pages = employeePages();
  await employee({ [ME]: [PAUSED, pages[ME]] });
  expect(document.getElementById("confirm-dlg").open).toBe(true);
  const before = asked();
  shown();
  await wait(200);
  expect(server.sent(ME)).toHaveLength(2);                          // the paused read, asked again: 200
  expect(document.getElementById("confirm-dlg").open).toBe(false);
  expect(asked()).toBe(before);
});
