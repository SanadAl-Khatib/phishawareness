// An answer that comes after the sign-in that asked has ended (FX37, found by
// group (d) with FX36): it belongs to that sign-in - it lands nowhere. Not on
// the next sign-in's page, not as an error thrown on the signed-out screen,
// not as a notice or a signing-out of the next one. The administrator's pages
// and actions, and the employee's dashboard and "This wasn't me".
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OVERVIEW = "GET /api/portal/admin/overview";
const EMPLOYEES = "GET /api/portal/admin/employees";
const SYNC = "POST /api/portal/admin/sync";
const ACTIVITY = "GET /api/portal/admin/activity";
const REVIEW = "GET /api/portal/admin/activity/review";
const ME = "GET /api/portal/me";
const WASNT_ME = "POST /api/portal/security/wasnt-me";
const overview = (employees) => ({ body: { by_status: {}, employees, modules: 0, flagged: [], recent_tickets: [],
                                           pending_escalations: [] } });
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OLD_ROW = { id: "u9", full_name: "Old Answer", email: "old@example.test", department: "IT", status: "active",
                  band: "Low", hrs: 1, outstanding: 0, needs_inperson: false, two_step: false };
let server, page, heard, onError;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  heard = [];
  onError = (reason) => { heard.push(String(reason)); };
  process.on("unhandledRejection", onError);
});
afterEach(() => {
  process.off("unhandledRejection", onError);
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const view = () => document.getElementById("view").textContent;
const toast = () => document.getElementById("toast").textContent;
async function admin(routes) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), [ADM_OUT]: { status: 204 }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// signed out, then signed in again in the same tab: the next sign-in's overview
async function outAndIn() {
  page.App.logout();
  await wait(200);
  page.App.enter("admin");
  await wait(200);
  expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
}

describe("an administrator's page asked for before the sign-out (FX37)", () => {
  test("the overview's late answer does not overwrite the next sign-in's overview", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: [() => held.promise, overview(7)] });
    await outAndIn();
    expect(document.querySelector("#admbody .stat .n").textContent).toBe("7");
    held.resolve(overview(99));
    await wait(200);
    expect(document.querySelector("#admbody .stat .n").textContent).toBe("7");
    expect(heard).toEqual([]);
  });

  test("... nor throws on the signed-out screen", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: [() => held.promise, overview(7)] });
    page.App.logout();
    await wait(200);
    expect(document.getElementById("admbody")).toBeNull();
    held.resolve(overview(99));
    await wait(200);
    expect(heard).toEqual([]);
    expect(view()).not.toContain("99");
  });

  test("the Employees page's late answer does not replace the next sign-in's overview", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: overview(7), [EMPLOYEES]: () => held.promise });
    page.Adm.tab("employees");
    await wait(200);
    expect(server.sent(EMPLOYEES)).toHaveLength(1);
    await outAndIn();
    held.resolve({ body: [OLD_ROW] });
    await wait(200);
    expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
    expect(view()).not.toContain("old@example.test");
    expect(heard).toEqual([]);
  });

  test("a sync answered after the sign-out says nothing, and asks for no overview", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: overview(7), [SYNC]: () => held.promise });
    page.Adm.sync();
    await wait(0);
    expect(server.sent(SYNC)).toHaveLength(1);
    await outAndIn();
    const asked = server.sent(OVERVIEW).length;
    held.resolve({ body: { synced: 3, changed: 1 } });
    await wait(400);
    expect(toast()).not.toContain("Synced");
    expect(server.sent(OVERVIEW)).toHaveLength(asked);
    expect(heard).toEqual([]);
  });

  test("a refusal answered after the sign-out is not said on the next sign-in's page", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: overview(7), [EMPLOYEES]: () => held.promise });
    page.Adm.tab("employees");
    await wait(200);
    await outAndIn();
    held.resolve({ status: 500, body: { detail: "Old trouble." } });
    await wait(400);
    expect(toast()).not.toContain("Old trouble.");
    expect(heard).toEqual([]);
  });

  test("the ended sign-in's 401, answered after the next sign-in, does not sign the next one out", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: overview(7), [EMPLOYEES]: () => held.promise });
    page.Adm.tab("employees");
    await wait(200);
    await outAndIn();
    held.resolve({ status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
    await wait(400);
    expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
    expect(page.App.state.admin).not.toBeNull();
    expect(heard).toEqual([]);
  });

  test("... nor does its 'another account' answer", async () => {
    const held = deferred();
    await admin({ [OVERVIEW]: overview(7), [EMPLOYEES]: () => held.promise });
    page.Adm.tab("employees");
    await wait(200);
    await outAndIn();
    held.resolve({ status: 409, body: { detail: "Another account is signed in.", code: "other_account" } });
    await wait(400);
    expect(document.querySelector("#admbody h2").textContent).toBe("Overview");
    expect(page.App.state.admin).not.toBeNull();
    expect(heard).toEqual([]);
  });

  test("an entry marked reviewed: the list read after the sign-out says nothing on the next sign-in's page",
    async () => {
      const held = deferred();
      const ENTRY = { id: "e1", account: "ann@example.test", kind: "copied_device", high: true, browser: "Firefox",
                      network: "203.0.113.0/24", at: "2026-10-28T08:15:00+00:00", count: 1, reviewed_at: null,
                      reviewed_by: null, note: null };
      await admin({ [OVERVIEW]: overview(7), [ACTIVITY]: [{ body: [] }, () => held.promise],
                    [REVIEW]: { body: { entries: [ENTRY] } },
                    "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "ok" } } });
      await page.Adm.tab("activity");
      await wait(200);
      page.Adm.askReview("e1");
      document.getElementById("review-note").form.dispatchEvent(
        new Event("submit", { cancelable: true, bubbles: true }));
      await wait(0);
      await wait(0);
      expect(server.sent(ACTIVITY)).toHaveLength(2);           // the list read again, held
      await outAndIn();
      held.resolve({ body: [] });
      await wait(400);
      expect(region("say")).not.toContain("Marked as reviewed");
      expect(document.activeElement?.id).not.toBe("rv-h");
      expect(heard).toEqual([]);
    });
});

describe("an employee's answer asked for before the sign-out (FX37)", () => {
  async function employee(routes) {
    server = portalServer({ ...employeePages(), [EMP_SESSION]: session(), [EMP_OUT]: { body: { status: "ok" } },
                            ...routes });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
  }
  async function outAndInAgain() {
    page.App.logout();
    await wait(200);
    page.App.enter("employee");
    await wait(200);
    expect(document.querySelector("#view h2").textContent).toBe("My training dashboard");
  }
  const status = () => document.querySelector("#view .badge.status").textContent;

  test("the dashboard's late answer is not the next sign-in's page, nor its account", async () => {
    const pages = employeePages();
    const held = deferred();
    await employee({ [ME]: [pages[ME], () => held.promise, pages[ME]] });
    page.Emp.dashboard("training");
    await wait(0);
    expect(server.sent(ME)).toHaveLength(2);
    await outAndInAgain();
    held.resolve(employeePages({ id: "u0", email: "old@example.test", status: "remediation" })[ME]);
    await wait(200);
    expect(status()).toBe("active");
    expect(page.App.state.empUser.email).toBe("ann@example.test");
    expect(heard).toEqual([]);
  });

  test("\"This wasn't me\" answered after the sign-out does not sign the next sign-in out", async () => {
    const held = deferred();
    await employee({ [WASNT_ME]: () => held.promise });
    page.Emp.doWasntMe();
    await wait(0);
    expect(server.sent(WASNT_ME)).toHaveLength(1);
    await outAndInAgain();
    held.resolve({ body: { status: "reported", link: "sent" } });
    await wait(200);
    expect(document.querySelector("#view h2").textContent).toBe("My training dashboard");
    expect(page.App.state.empUser).not.toBeNull();
    expect(heard).toEqual([]);
  });
});
