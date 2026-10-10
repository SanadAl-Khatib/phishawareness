// Signing out of the portal (review CR-M1): only the server's yes signs the
// browser out - its session and the httpOnly cookie stay otherwise, and the
// next person at a shared computer would be let in as this one. The session
// signed out is the one this tab watches (a link page may show the employee
// screens while an administrator is signed in).
import {
  MIN, NETWORK, button, dialog, employeePages, loadPortal, portalServer, region, session,
  unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function employee(routes = {}) {
  server = portalServer({ ...employeePages(), [EMP_SESSION]: session(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(0);
}
async function admin({ idleMin = 30, routes = {} } = {}) {
  server = portalServer({
    [ADM_SESSION]: session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1",
                             idleMin }),
    "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(0);
}
const signOut = async () => { document.getElementById("logoutBtn").click(); await wait(200); };
const who = () => document.getElementById("who").textContent;

test("the server's yes signs the browser out", async () => {
  await employee({ [EMP_OUT]: { body: { status: "signed_out" } } });
  await signOut();
  expect(server.sent(EMP_OUT)).toHaveLength(1);
  expect(who()).toBe("");
  expect(document.querySelector("h2").textContent).toBe("How would you like to continue?");
  expect(region("say")).toBe("Signed out.");
  const asked = server.sent(EMP_SESSION).length;
  await wait(5 * MIN);
  expect(server.sent(EMP_SESSION)).toHaveLength(asked);     // the watch stopped
});

test.each([
  ["a server error", { status: 500, body: { detail: "Internal Server Error" } }],
  ["no answer", NETWORK],
  ["a refusal", { status: 403, body: { detail: "CSRF check failed" } }],
])("%s keeps the user signed in and says so", async (_why, answer) => {
  await employee({ [EMP_OUT]: answer });
  await signOut();
  expect(region("oops")).toBe("Could not sign out - try again.");
  expect(who()).toBe("ann@example.test");
  expect(document.querySelector("h2").textContent).toBe("My training dashboard");
  const asked = server.sent(EMP_SESSION).length;
  await wait(MIN);
  expect(server.sent(EMP_SESSION).length).toBeGreaterThan(asked);   // still watched
});

test("refused because this browser is now another account's: that screen, nothing else", async () => {
  await employee({ [EMP_OUT]: { status: 409, body: {
    detail: "This browser is now signed in to another account.", code: "other_account" } } });
  await signOut();
  expect(server.sent(EMP_OUT)[0].headers["X-Portal-As"]).toBe("u1");
  expect(document.querySelector("h2").textContent).toBe("Signed in to another account");
  expect(who()).toBe("");
  expect(region("oops")).toBe("This browser is now signed in to another account.");
});

test("a busy server's own sentence is said, still signed in", async () => {
  await employee({ [EMP_OUT]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } });
  await signOut();
  expect(region("oops")).toBe("The server is busy - try again in a moment.");
  expect(who()).toBe("ann@example.test");
});

test("a link page opened while an administrator is signed in: Sign out ends the ADMIN session", async () => {
  await admin({ idleMin: 3, routes: {
    "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
    [ADM_OUT]: { body: { status: "signed_out" } } } });
  window.history.replaceState(null, "", "/#link=reset-token");
  window.dispatchEvent(new Event("hashchange"));
  await wait(200);
  expect(document.querySelector("h2").textContent).toBe("Choose a new password");
  await wait(MIN + 1000);                                   // the admin's "Still there?"
  button("Sign out", dialog()).click();
  await wait(200);
  expect(server.sent(ADM_OUT)).toHaveLength(1);
  expect(server.sent(EMP_OUT)).toHaveLength(0);
});

describe("a used link signs this browser out", () => {
  async function useLink(signOutAnswer) {
    server = portalServer({
      "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
      "POST /api/portal/account/link/complete": { body: { email: "ann@example.test" } },
      [EMP_OUT]: signOutAnswer });
    window.history.replaceState(null, "", "/#link=reset-token");
    page = loadPortal();
    page.App.boot();
    await wait(200);
    document.getElementById("np1").value = "four unrelated words here";
    document.getElementById("np2").value = "four unrelated words here";
    document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(document.querySelector("h2").textContent).toBe("Sign in");
  }

  test("signed out: sign in with the new password", async () => {
    await useLink({ body: { status: "signed_out" } });
    expect(region("say")).toBe("Your password is set - sign in with it.");
    expect(region("oops")).toBe("");
  });

  test("a sign-out that failed is said, not hidden", async () => {
    await useLink(NETWORK);
    expect(region("oops")).toMatch(/^Your password is set\. This browser may still be signed in/);
  });

  test("whoever is signed in here: that sign-out goes without the tab's account", async () => {
    await employee({
      "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: "ann@example.test" } },
      "POST /api/portal/account/link/complete": { body: { email: "ann@example.test" } },
      [EMP_OUT]: { body: { status: "signed_out" } } });
    window.history.replaceState(null, "", "/#link=reset-token");
    window.dispatchEvent(new Event("hashchange"));
    await wait(200);
    document.getElementById("np1").value = "four unrelated words here";
    document.getElementById("np2").value = "four unrelated words here";
    document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(server.sent(EMP_OUT)[0].headers).not.toHaveProperty("X-Portal-As");
    expect(server.sent(EMP_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
  });
});
