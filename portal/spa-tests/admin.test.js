// The portal's administrator screens (Phase 6a-2 + the review round): the
// sign-in binds the tab to exactly the account the server names; the
// screens after it.
import { MIN, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/admin/auth/login";
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "super_admin", tenant_id: null };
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

async function signIn(routes = {}) {
  server = portalServer({
    [ADM_SESSION]: [{ status: 401, body: { detail: "You are signed out.", code: "signed_out" } },
                    session(BOSS)],
    [LOGIN]: { body: { admin: BOSS, signed_in_until: new Date(T0 + 480 * MIN).toISOString() } },
    "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  document.getElementById("ae").value = BOSS.email;
  document.getElementById("ap").value = "correct horse battery staple";
  document.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

test("an overview that cannot be loaded says so in a card of its own (review C3)", async () => {
  await signIn({ "GET /api/portal/admin/overview": [
    { status: 500, body: { detail: "Internal Server Error" } }, OVERVIEW] });
  const h2 = document.querySelector("#admbody h2");
  expect(h2.textContent).toBe("The overview could not be loaded");
  expect(document.activeElement).toBe(h2);
  expect(document.body.textContent).not.toContain("Loading...");
  expect(region("oops")).toBe("Internal Server Error");
  expect(region("say")).toBe("");                       // not "Signed in." over it
  [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again").click();
  await wait(200);
  expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
  // the clicked button went with the card: the focus on the new heading (re-review RR-2)
  expect(document.activeElement).toBe(document.querySelector("#admbody h2"));
});

test("a session that ended while the overview loads: the signed-out screen, nothing over it", async () => {
  await signIn({ "GET /api/portal/admin/overview": { status: 401, body: {
                   detail: "You were signed out.", code: "signed_in_elsewhere" } },
                 "POST /api/portal/admin/auth/logout": { status: 204 } });
  expect(document.querySelector("h2").textContent).toBe("You are signed out");
  expect(document.getElementById("admbody")).toBeNull();
  expect(region("oops")).toBe("You were signed out.");   // that screen's reason, nothing else
});

test("the tab is bound to exactly the account the sign-in names (review CR-L6)", async () => {
  await signIn();
  expect(page.App.state.admin).toStrictEqual(BOSS);
  expect(document.getElementById("who").textContent).toBe("boss@acme.test");
});
