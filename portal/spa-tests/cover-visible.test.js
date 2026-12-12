// Phase 8 chat 59, N2405 (the manager's call for both apps; the security review's S58-3): the session question's 200
// takes the cover away only while the page is shown (`document.visibilityState === "visible"`). A page that is hidden -
// on its way into the back-forward cache and still running, which N2308's half-second question would otherwise show -
// stays covered; shown again, it asks (visibilitychange, as before) and that answer shows it.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const covered = () => document.documentElement.hasAttribute("data-away");
const asked = () => server.sent(SESSION).length;
let server, restore = null;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (restore) restore();
  restore = null;
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function employee() {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return page;
}
const left = () => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
const restored = () => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
// the page's visibility from now on (jsdom's is "visible"); `show` also tells the page, as a browser does
function visibility(state, { show = false } = {}) {
  if (restore) restore();
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  restore = () => {
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
  };
  if (show) document.dispatchEvent(new Event("visibilitychange"));
}
// the session question held until the test answers it
function held() {
  const waiting = [], ok = session();
  server.on(SESSION, () => { const d = deferred(); waiting.push(d); return d.promise; });
  return { get count() { return waiting.length; },
           answer() { waiting.shift().resolve(ok()); return wait(10); } };
}

test("a pagehide that led nowhere, the page hidden: N2308's question is answered 200 and the page stays covered; "
  + "shown again it asks, and that 200 shows it", async () => {
  await employee();
  visibility("hidden");
  left();
  const before = asked();
  await wait(600);                                             // the half-second question
  expect(asked()).toBe(before + 1);
  expect(covered()).toBe(true);                                // its 200 came while the page was hidden
  visibility("visible", { show: true });
  await wait(10);
  expect(asked()).toBe(before + 2);
  expect(covered()).toBe(false);
});

test("back from the cache: a 200 that arrives while the page is hidden again leaves the cover; shown, the next "
  + "question's 200 shows it", async () => {
  await employee();
  const q = held();
  left();
  restored();
  await wait(10);
  expect(q.count).toBe(1);
  visibility("hidden");
  await q.answer();
  expect(covered()).toBe(true);
  visibility("visible", { show: true });
  await wait(10);
  expect(q.count).toBe(1);                                     // the next question, asked when shown
  await q.answer();
  expect(covered()).toBe(false);
});

test("only the 200 waits for the page to be shown: an end answered while it is hidden draws its screen and takes the "
  + "cover away (R4 - nothing of the account is left to hide)", async () => {
  await employee();
  server.on("POST /api/portal/auth/logout", { status: 204 });
  visibility("hidden");
  left();
  server.on(SESSION, { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
  await wait(600);
  expect(covered()).toBe(false);
  expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
});

test("shown all along: the 200 shows the page as before", async () => {
  await employee();
  const q = held();
  left();
  restored();
  await wait(10);
  await q.answer();
  expect(covered()).toBe(false);
});
