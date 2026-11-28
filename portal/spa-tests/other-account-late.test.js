// FX12 (chat 44's open note O2): an answer for a sign-in this tab has left lands nowhere - also when the tab left
// it because the browser was signed in to another account (409 `other_account`) and went on as that one. FX37's
// guard drops an answer when the page's counter of the sign-in (pageRun) has moved - but only a sign-out and an
// end moved it (forget()): "Signed in to another account" kept it, so the old account's answers still on their
// way were taken. ann's dashboard, late, made the tab hers again over bob's: her address in the header, her
// dashboard drawn, the next request sent as her (X-Portal-As); a late failure of hers said "Your training could
// not be loaded" over his. The administrators' pages the same.
import { MIN, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ME = "GET /api/portal/me";
const OVERVIEW = "GET /api/portal/admin/overview";
const OTHER = { status: 409, body: { detail: "This browser is now signed in to another account.",
                                     code: "other_account" } };
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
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

const $ = (id) => document.getElementById(id);
const heading = () => $("view").querySelector("h2").textContent;
async function continueAsThatAccount() {
  expect(heading()).toBe("Signed in to another account");
  [...$("view").querySelectorAll("button")].find((b) => b.textContent === "Continue as that account").click();
  await wait(200);
}

describe("an answer of a sign-in the tab left for another account lands nowhere (FX12, O2)", () => {
  const ann = employeePages();
  const BOB = { body: { ...ann[ME].body, id: "u2", email: "bob@example.test", status: "remediation" } };
  test.each([
    ["her dashboard, late", ann[ME]],
    ["her dashboard's failure, late", BUSY],
  ])("the employee's dashboard: %s - bob's stays", async (_, late) => {
    const held = deferred();
    const bob = session({ id: "u2", email: "bob@example.test" });
    // ann's tab: her check and the watch's first poll; a minute on, another account; then bob's
    server = portalServer({ ...ann, [EMP_SESSION]: [session()(), session()(), OTHER, bob(), bob()],
                            [ME]: [() => held.promise, BOB] });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await wait(MIN);
    await continueAsThatAccount();
    expect($("who").textContent).toBe("bob@example.test");
    expect($("view").querySelector(".badge.status").textContent).toBe("remediation");
    held.resolve(late);                                           // ann's /me, answered at last
    await wait(200);
    expect($("who").textContent).toBe("bob@example.test");        // was: ann@example.test
    expect(heading()).toBe("My training dashboard");
    expect($("view").querySelector(".badge.status").textContent).toBe("remediation");
    expect(region("oops")).toBe("");
    await wait(MIN);                                              // the next request is bob's
    expect(server.sent(EMP_SESSION).at(-1).headers["X-Portal-As"]).toBe("u2");
  });

  test("the administrator's overview, late - the new administrator's stays", async () => {
    const held = deferred();
    const A = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
    const B = { id: "pa-2", email: "boss2@acme.test", role: "org_admin", tenant_id: "t1" };
    const overview = (employees) => ({ body: { by_status: {}, employees, modules: 0, flagged: [], recent_tickets: [],
                                               pending_escalations: [] } });
    server = portalServer({ [ADM_SESSION]: [session(A)(), session(A)(), OTHER, session(B)(), session(B)()],
                            [OVERVIEW]: [() => held.promise, overview(7)] });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await wait(MIN);
    await continueAsThatAccount();
    expect($("who").textContent).toBe("boss2@acme.test");
    const employees = () => $("admbody").querySelector(".stat .n").textContent;
    expect(employees()).toBe("7");
    held.resolve(overview(3));                                    // A's overview, answered at last
    await wait(200);
    expect(employees()).toBe("7");                                // was: 3 - A's
    expect($("who").textContent).toBe("boss2@acme.test");
  });
});
