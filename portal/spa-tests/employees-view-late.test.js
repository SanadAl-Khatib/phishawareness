// F1 point 2 (Phase 7b's Gate 2; the manager's N651): inside the administrator's Employees page, an employee's page
// ("View") and the list ("All employees") moved no counter (FX132's N843: home() alone moved it) - whichever answer
// came last drew: "View" for one employee and then for another drew the first over the second when its answer came
// late; an Assign or a reset on an employee's page drew that page again over the list chosen meanwhile. Now each
// choice of view moves the page counter, as a choice of page does: the later choice wins - an earlier view's answer,
// and the re-read of a change pressed on a view left, draw, say and focus nothing. (A change's own toast stays: it
// says what was done - FX132.)
import { deferred, loadPortal, portalServer, pressEscape, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMPLOYEES = "GET /api/portal/admin/employees";
const ANN_READ = "GET /api/portal/admin/employees/u1";
const BOB_READ = "GET /api/portal/admin/employees/u2";
const MODULES = "GET /api/portal/admin/modules";
const ASSIGN = "POST /api/portal/admin/employees/u1/assign";
const RESET = "POST /api/portal/admin/employees/u1/reset-two-step";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 2, modules: 1, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const person = (id, full_name, email) => ({ id, full_name, email, job_title: "Clerk", department: "Finance",
                                             status: "active", band: "Low", hrs: 10, outstanding: 0,
                                             needs_inperson: false, campaigns_scored: 1, onboarded: true,
                                             two_step: true, assignments: [] });
const ANN = person("u1", "Ann Lee", "ann@example.test");
const BOB = person("u2", "Bob Ray", "bob@example.test");
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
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
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const heading = () => text($("admbody").querySelector("h1"));
async function tap(label, root = $("view")) {
  const b = buttonsIn(root).find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// "View" on the row of `name`
async function view(name) {
  const row = [...$("admbody").querySelectorAll("tr")].find((r) => r.textContent.includes(name));
  const b = row.querySelector("button");
  b.focus();
  b.click();
  await wait(200);
}
// the employee page's "<- All employees" (a button since item 13)
async function allEmployees() {
  const back = [...$("admbody").querySelectorAll("button")].find((x) => x.textContent.includes("All employees"));
  back.click();
  await wait(200);
}
// every text the status line, the alert line and the toast take from now on
function heard() {
  const took = [];
  for (const id of ["say", "oops", "toast"]) {
    const box = $(id);
    new MutationObserver(() => took.push(`${id}: ${box.textContent}`))
      .observe(box, { childList: true, characterData: true, subtree: true });
  }
  return () => took.filter((t) => !t.endsWith(": "));
}
async function employeesPage(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), [OVERVIEW_READ]: OVERVIEW, [EMPLOYEES]: { body: [ANN, BOB] },
                          [ANN_READ]: { body: ANN }, [BOB_READ]: { body: BOB }, [MODULES]: { body: [MODULE] },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Employees");
  expect(heading()).toBe("Employees");
}
// The view chosen later stays once the earlier answer is in: its heading, the focus where it was, nothing said.
async function stays(held, answer, title, said = []) {
  expect(heading()).toBe(title);
  const focus = document.activeElement, took = heard();
  held.resolve(answer);
  await wait(400);
  expect(heading()).toBe(title);
  expect(document.activeElement).toBe(focus);
  expect(took()).toEqual(said);
}

describe("\"View\" for one employee, then for another: the later choice wins", () => {
  test("the first one's late page draws nothing over the second's", async () => {
    const held = deferred();
    await employeesPage({ [ANN_READ]: () => held.promise });
    await view("Ann Lee");
    await view("Bob Ray");
    await stays(held, { body: ANN }, "Bob Ray");
  });

  test("the first one's late refusal is not toasted over the second's page", async () => {
    const held = deferred();
    await employeesPage({ [ANN_READ]: () => held.promise });
    await view("Ann Lee");
    await view("Bob Ray");
    await stays(held, BUSY, "Bob Ray");
  });

  test("both on their way, the first answering first: it draws nothing - the second is drawn when it comes",
    async () => {
      const ann = deferred(), bob = deferred();
      await employeesPage({ [ANN_READ]: () => ann.promise, [BOB_READ]: () => bob.promise });
      await view("Ann Lee");
      await view("Bob Ray");
      await stays(ann, { body: ANN }, "Employees");                   // the list is still what is shown
      bob.resolve({ body: BOB });
      await wait(400);
      expect(heading()).toBe("Bob Ray");
    });
});

describe("a change on an employee's page, then \"All employees\": the list stays", () => {
  test("Assign: its toast says what was done; the employee's page is not read again over the list", async () => {
    const held = deferred();
    await employeesPage({ [ASSIGN]: () => held.promise });
    await view("Ann Lee");
    await tap("Assign");
    await allEmployees();
    const asked = server.sent(ANN_READ).length;
    // the tab's first toast: heard with how to reach its Dismiss (A56-2, N1959)
    await stays(held, { body: { status: "assigned" } }, "Employees", [`toast: ${withF8("Module assigned.")}`]);
    expect(server.sent(ANN_READ)).toHaveLength(asked);
  });

  test("Reset two-step sign-in, its dialog closed anyway: not read again - what was done said in the toast (16 g)",
    async () => {
    const held = deferred();
    await employeesPage({ [RESET]: () => held.promise });
    await view("Ann Lee");
    await tap("Reset two-step sign-in");
    $("rc").value = "123456";
    $("reset-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    document.activeElement.blur();
    pressEscape({ held: false });                                     // closed by the browser itself (FX20)
    expect($("reset-dlg").open).toBe(false);
    await allEmployees();
    const asked = server.sent(ANN_READ).length;
    await stays(held, { body: { status: "reset" } }, "Employees", [`toast: ${withF8("Two-step sign-in was reset for "
      + "ann@example.test - their sign-ins have ended, and they set it up again at their next sign-in.")}`]);
    expect(server.sent(ANN_READ)).toHaveLength(asked);
  });
});

describe("a change's own re-read is no choice of view: it moves nothing (as before - FX132's N843)", () => {
  const RESET_DONE = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it "
    + "up again at their next sign-in.";
  async function assignThenReset(routes) {
    await employeesPage(routes);
    await view("Ann Lee");
    await tap("Assign");                                              // on its way
    await tap("Reset two-step sign-in");
    $("rc").value = "123456";
    $("reset-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
  }
  test("Assign answered while a reset is on its way: the reset then still says it was reset", async () => {
    const assign = deferred(), reset = deferred();
    await assignThenReset({ [ASSIGN]: () => assign.promise, [RESET]: () => reset.promise });
    assign.resolve({ body: { status: "assigned" } });
    await wait(400);
    const asked = server.sent(ANN_READ).length;
    reset.resolve({ body: { status: "reset" } });
    await wait(400);
    expect($("reset-dlg").open).toBe(false);
    expect(server.sent(ANN_READ)).toHaveLength(asked + 1);            // the page read again after the reset
    expect($("say").textContent).toBe(RESET_DONE);
    expect(heading()).toBe("Ann Lee");
  });

  test("a reset answered while an Assign is on its way: the Assign then still reads the page again", async () => {
    const assign = deferred();
    await assignThenReset({ [ASSIGN]: () => assign.promise, [RESET]: { body: { status: "reset" } } });
    expect($("say").textContent).toBe(RESET_DONE);
    const asked = server.sent(ANN_READ).length;
    assign.resolve({ body: { status: "assigned" } });
    await wait(400);
    expect(server.sent(ANN_READ)).toHaveLength(asked + 1);
    expect(heading()).toBe("Ann Lee");
  });
});

describe("as before", () => {
  test("Assign with no other choice: its toast, and the employee's page read again", async () => {
    await employeesPage({ [ASSIGN]: { body: { status: "assigned" } } });
    await view("Ann Lee");
    const asked = server.sent(ANN_READ).length;
    await tap("Assign");
    await wait(200);
    expect(server.sent(ANN_READ)).toHaveLength(asked + 1);
    expect(heading()).toBe("Ann Lee");
  });

  test("\"All employees\" from an employee's page: the list", async () => {
    await employeesPage();
    await view("Ann Lee");
    await allEmployees();
    expect(heading()).toBe("Employees");
  });
});
