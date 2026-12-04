// Phase 8, the portal plan's item 16 (b) - the user's I1 list: "I'm an employee" then "I'm an administrator" (or the
// reverse) while the first one's "am I signed in?" check is on its way: the first answer, coming last, drew its card -
// or its signed-in pages - over the later choice. Now only the latest choice's answer is taken: an earlier one's,
// and one that comes after the start page or a link page took the tab, draws and says nothing.
import { deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait } from
  "./harness.js";

const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  window.location.hash = "";
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent.trim();
const card = (words) => [...$("view").querySelectorAll("button.card")].find((b) => b.textContent.includes(words));
function start(routes) {
  server = portalServer(routes);
  page = loadPortal();
  page.App.boot();
}

test("I'm an employee, then I'm an administrator: the employee's late answer draws nothing over the administrator's card",
  async () => {
    const held = deferred();
    start({ [EMP_SESSION]: () => held.promise, [ADM_SESSION]: signedOut() });
    card("I'm an employee").click();
    await wait(0);
    card("I'm an administrator").click();
    await wait(200);
    expect(h1()).toBe("Administrator sign in");
    const focused = document.activeElement;
    held.resolve(signedOut());
    await wait(200);
    expect([h1(), document.activeElement, region("say"), region("oops")])
      .toEqual(["Administrator sign in", focused, "", ""]);
    expect($("modeLabel").textContent).toBe("Administrator");
  });

test("I'm an administrator, then I'm an employee: the administrator's late yes is not taken - no pages of theirs",
  async () => {
    const held = deferred();
    start({ [ADM_SESSION]: () => held.promise, [EMP_SESSION]: signedOut(), ...employeePages() });
    card("I'm an administrator").click();
    await wait(0);
    card("I'm an employee").click();
    await wait(200);
    expect(h1()).toBe("Sign in");
    held.resolve(session(ADMIN)());
    await wait(200);
    expect([h1(), $("who").textContent, $("modeLabel").textContent]).toEqual(["Sign in", "", "Employee"]);
    expect(server.sent("GET /api/portal/admin/overview")).toEqual([]);
  });

test("I'm an employee, then Back to the start page: the late answer draws nothing over it", async () => {
  const held = deferred();
  start({ [EMP_SESSION]: () => held.promise });
  card("I'm an employee").click();
  await wait(0);
  page.App.landing();
  held.resolve(signedOut());
  await wait(200);
  expect(h1()).toBe("How would you like to continue?");
});

test("I'm an employee, then a link pasted into the tab: the late answer draws nothing over the link's page", async () => {
  const held = deferred();
  start({ [EMP_SESSION]: () => held.promise,
          "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } } });
  card("I'm an employee").click();
  await wait(0);
  window.location.hash = "#link=tok-123";
  await wait(200);
  expect(h1()).toBe("Choose a new password");
  held.resolve(signedOut());
  await wait(200);
  expect(h1()).toBe("Choose a new password");
});

test("one choice, answered: its card as before; the same card pressed twice: one check, its card", async () => {
  start({ [EMP_SESSION]: signedOut() });
  card("I'm an employee").click();
  await wait(200);
  expect(h1()).toBe("Sign in");
  unloadPortal();
  const held = deferred();
  start({ [ADM_SESSION]: () => held.promise });
  card("I'm an administrator").click();
  card("I'm an administrator").click();                              // busy: refused
  held.resolve(signedOut());
  await wait(200);
  expect(h1()).toBe("Administrator sign in");
  expect(server.sent(ADM_SESSION)).toHaveLength(1);
});

test("I'm an employee, then I'm an administrator: the employee's late 'could not be checked' draws nothing either",
  async () => {
    const held = deferred();
    start({ [EMP_SESSION]: () => held.promise, [ADM_SESSION]: signedOut() });
    card("I'm an employee").click();
    await wait(0);
    card("I'm an administrator").click();
    await wait(200);
    held.resolve({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    await wait(200);
    expect([h1(), region("oops")]).toEqual(["Administrator sign in", ""]);
  });

test("a left sign-in's sign-out tried first (N654), then the other card: the earlier choice reads and marks nothing",
  async () => {
    const held = deferred();
    start({ "POST /api/portal/auth/logout": () => held.promise, [ADM_SESSION]: signedOut() });
    page.App.leftSignedIn("employee", "u1", "csrf-emp");                // this browser's employee session, left
    card("I'm an employee").click();                                    // its sign-out tried first: on its way
    await wait(0);
    card("I'm an administrator").click();
    await wait(200);
    expect(h1()).toBe("Administrator sign in");
    held.resolve({ status: 204 });
    await wait(200);
    expect([h1(), $("modeLabel").textContent]).toEqual(["Administrator sign in", "Administrator"]);
    expect(server.sent(EMP_SESSION)).toEqual([]);
  });
