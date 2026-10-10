// The portal's administrator screens (Phase 6a-2 + the review round): the
// sign-in binds the tab to exactly the account the server names; the
// screens after it.
import { MIN, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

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

test("the tab is bound to exactly the account the sign-in names (review CR-L6)", async () => {
  await signIn();
  expect(page.App.state.admin).toStrictEqual(BOSS);
  expect(document.getElementById("who").textContent).toBe("boss@acme.test");
});
