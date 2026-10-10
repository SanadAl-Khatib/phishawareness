// A session that ended, shown in the portal (Phase 6a-2 step 7 + the review
// round): the signed-out screen says why (and, for a newer sign-in, where it
// came from) - and then this browser forgets that sign-in, or the same screen
// with the previous user's details would come back at every visit for hours.
import {
  MIN, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const WHERE = { at: "2026-10-10T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" };
const ELSEWHERE = signedOut("signed_in_elsewhere",
  "You were signed out because this account signed in somewhere else.", WHERE);
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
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

async function start(kind, routes) {
  server = portalServer(routes);
  page = loadPortal();
  page.App.boot();
  page.App.enter(kind);
  await wait(0);
}

describe("after saying why, the browser forgets that sign-in (review CR-L5)", () => {
  test("an employee's: ?ended=1 with this page's CSRF value, not as the tab's account", async () => {
    await start("employee", { ...employeePages(), [EMP_SESSION]: [session(), session(), ELSEWHERE],
                              [EMP_OUT]: { status: 204 } });
    await wait(MIN + 200);
    expect(document.querySelector("h2").textContent).toBe("You are signed out");
    const [forget] = server.sent(EMP_OUT);
    expect(forget.query.get("ended")).toBe("1");
    expect(forget.headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(forget.headers).not.toHaveProperty("X-Portal-As");
  });

  test("an administrator's too", async () => {
    await start("admin", {
      [ADM_SESSION]: [session(BOSS), session(BOSS), ELSEWHERE],
      "GET /api/portal/admin/overview": OVERVIEW, [ADM_OUT]: { status: 204 } });
    await wait(MIN + 200);
    expect(document.querySelector("h2").textContent).toBe("You are signed out");
    expect(server.sent(ADM_OUT)[0].query.get("ended")).toBe("1");
    expect(server.sent(ADM_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
  });

  test("a page load that finds an ended sign-in forgets it too", async () => {
    await start("employee", { [EMP_SESSION]: ELSEWHERE, [EMP_OUT]: { status: 204 } });
    await wait(200);
    expect(document.querySelector("h2").textContent).toBe("You are signed out");
    expect(server.sent(EMP_OUT)).toHaveLength(1);
  });

  test("a failure to forget changes nothing on the screen", async () => {
    await start("employee", { [EMP_SESSION]: ELSEWHERE, [EMP_OUT]: { status: 503, body: {} } });
    await wait(200);
    expect(document.querySelector("h2").textContent).toBe("You are signed out");
    expect(region("oops")).toMatch(/^You were signed out because this account signed in somewhere else\./);
  });
});
