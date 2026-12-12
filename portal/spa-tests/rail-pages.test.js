// Phase 8, item 5b (BW1): the account's pages live in the rail's navigation ("Pages") - drawn by the page that has
// them (the employee's dashboard, the administrator's pages) and gone whenever no one is signed in. They are the
// same real buttons as before - the one shown marked aria-current, each carrying this load's NONCE - and no
// longer a group inside the page. No page's name also names a button of the page, so a test's finder by name
// (harness.buttonsIn: the page, then the rail) finds one button.
import { employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const EMPLOYEE = ["My training", "Policies", "History", "Two-step sign-in", "Security"];
const ADMIN = ["Overview", "Employees", "Policies", "Modules", "Ticketing", "Settings", "Activity"];
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const pages = () => [...$("sideNav").querySelectorAll("button")];
const names = () => pages().map((b) => b.textContent.trim());
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(routes = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": { body: [] }, "POST /api/portal/auth/logout": { body: {} },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
async function admin(role) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test", role,
                                                                          tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": OVERVIEW });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}

describe("the rail's pages", () => {
  test("an employee's five, in order, the one shown marked - real buttons of this page, none left in the page", async () => {
    await employee();
    expect($("sideNav").hidden).toBe(false);
    expect(names()).toEqual(EMPLOYEE);
    expect(pages().map((b) => b.getAttribute("aria-current"))).toEqual(["page", null, null, null, null]);
    expect(pages().every((b) => b.type === "button" && b.dataset.n === page.NONCE)).toBe(true);
    expect($("view").querySelector(".tabs")).toBeNull();
    const inPage = Array.from($("view").getElementsByTagName("button"), (b) => b.textContent.trim());   // the page alone
    expect(inPage.filter((label) => EMPLOYEE.includes(label))).toEqual([]);
  });

  test("an organisation administrator's seven and an operator's four", async () => {
    await admin("org_admin");
    expect(names()).toEqual(ADMIN);
    expect(pages()[0].getAttribute("aria-current")).toBe("page");
    expect($("view").querySelector(".tabs")).toBeNull();
    unloadPortal();
    await admin("operator");
    expect(names()).toEqual(["Overview", "Employees", "Policies", "Modules"]);
  });

  test("a page chosen in the rail is drawn and marked, and the focus is on the new page's h1 (N706)", async () => {
    await employee();
    const history = pages().find((b) => b.textContent.trim() === "History");
    history.focus();
    history.click();
    await wait(200);
    expect($("empbody").textContent.trim()).toBe("No attempts yet.");
    const marked = $("sideNav").querySelector('[aria-current="page"]');
    expect(marked.textContent.trim()).toBe("History");
    expect(document.activeElement).toBe($("view").querySelector("h1"));
  });

  test("signed out - Sign out, the start page, the sign-in form - the rail lists no page", async () => {
    await employee();
    $("logoutBtn").click();
    await wait(200);
    expect(document.querySelector("#view h1").textContent).toBe("How would you like to continue?");
    expect([$("sideNav").hidden, pages().length]).toEqual([true, 0]);
    server.on("GET /api/portal/auth/session", signedOut());
    page.App.enter("employee");
    await wait(200);
    expect(document.querySelector("#view h1").textContent).toBe("Sign in");
    expect([$("sideNav").hidden, pages().length]).toEqual([true, 0]);
  });
});
