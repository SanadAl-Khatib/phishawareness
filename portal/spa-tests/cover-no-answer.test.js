// Phase 8 chat 59, N2403 (the manager's call for both apps; chat 58's open point 8): no request of the page has a time
// limit of its own, so a session question that hangs - no answer, no error - left the cover on "Checking your sign-in"
// with no button until the browser gave the request up. Now a covered page's question with no answer for 10 seconds
// makes the cover say what it says for no answer - the same sentence, with "Try again" - and nothing else changes: the
// question stays on its way and its 200 still shows the page; "Try again" asks a new one. The timer only says.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const ASKING = "This page is hidden until the server confirms that you are still signed in.";
const NO_ANSWER = "The server did not answer, so your sign-in could not be checked. This page stays hidden until it is.";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const shown = (el) => !el.classList.contains("hidden");
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

// an employee's page back from the cache, its session questions held until the test answers them
async function back() {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const waiting = [], ok = session();
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(150);
  expect(waiting).toHaveLength(1);
  return { waiting, ok };
}

test("no answer for 10 seconds: the cover says the server did not answer, with Try again - the question stays on its "
  + "way, nothing more is asked, and its 200, coming later, shows the page", async () => {
  const { waiting, ok } = await back();
  await wait(9_700);
  expect($("away-p").textContent).toBe(ASKING);
  expect(shown($("awayAgain"))).toBe(false);
  await wait(400);
  expect($("away-p").textContent).toBe(NO_ANSWER);
  expect(shown($("awayAgain"))).toBe(true);
  expect($("awayAgain").textContent).toBe("Try again");
  expect(covered()).toBe(true);
  await wait(20_000);
  expect(waiting).toHaveLength(1);                             // the timer only says
  waiting[0].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

test("Try again asks a new one, with 10 seconds of its own - the first question's late answer neither shows the page "
  + "nor stops the second's timer", async () => {
  const { waiting, ok } = await back();
  await wait(10_100);
  $("awayAgain").click();
  await wait(150);
  expect(waiting).toHaveLength(2);
  expect($("away-p").textContent).toBe(ASKING);
  expect(shown($("awayAgain"))).toBe(false);
  waiting[0].resolve(ok());                                     // the first: an older question now
  await wait(10);
  expect(covered()).toBe(true);
  await wait(10_000);
  expect($("away-p").textContent).toBe(NO_ANSWER);              // the second's 10 seconds
  waiting[1].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});

test("answered within 10 seconds: nothing said, the page shown", async () => {
  const { waiting, ok } = await back();
  await wait(5_000);
  waiting[0].resolve(ok());
  await wait(10);
  expect(covered()).toBe(false);
});
