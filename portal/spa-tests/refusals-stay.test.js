// Phase 8, the c52 brief's item 5 (agent D2's finding; RP4's rule): a refusal a person must act on was still a
// passing 2.6 s toast - every change refused through App.fail / failNamed ("The server is busy...", "Not retired:
// ..."), a lesson that could not be opened - and so was the sync's result when it names what is left to do ("2 not on
// the staff list", "PhishAwareness could not be asked about 1"), for 8 s. RP4's rule: what a person must act on stays
// until the next message - a refusal in the alert line, the sync's result in the status line; the toast is for "done"
// alone. And with no answer at all a refusal says the page's own words, never the browser's ("Failed to fetch").
import { NETWORK, buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait,
  withF8 } from "./harness.js";

const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const NO_ANSWER = "The portal did not answer - try again.";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] },
  "GET /api/portal/admin/policies": { body: [POLICY] }, "GET /api/portal/admin/modules": { body: [] },
};
const RETIRE = "DELETE /api/portal/admin/policies/p1";
const SYNC = "POST /api/portal/admin/sync";
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label) => press(buttonsIn($("view")).find((b) => text(b) === label));
const rail = (name) => press([...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name));
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// said, and still said long past a toast's 2.6 s - and never as a toast
async function stays(id, words) {
  expect(region(id)).toBe(words);
  expect(region("toast")).toBe("");
  await wait(10_000);
  expect(region(id)).toBe(words);
}

describe("a change refused stays in the alert line until the next message", () => {
  test("on its own page: the refusal's own words", async () => {
    await admin({ [RETIRE]: BUSY });
    await rail("Policies");
    await tap("Retire");
    await stays("oops", BUSY_WORDS);
  });

  test("answered once its page was left: named, on the page chosen", async () => {
    const held = deferred();
    await admin({ [RETIRE]: () => held.promise });
    await rail("Policies");
    await tap("Retire");
    await rail("Employees");
    held.resolve(BUSY);
    await wait(200);
    await stays("oops", `Not retired: ${BUSY_WORDS}`);
  });

  test("no answer at all: the page's own words, never the browser's", async () => {
    await admin({ [RETIRE]: NETWORK });
    await rail("Policies");
    await tap("Retire");
    await stays("oops", NO_ANSWER);
  });

  test("a lesson that cannot be opened: said on the training page, and it stays", async () => {
    const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                        module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/assignments": { body: ASSIGNED },
                            "GET /api/portal/assignments/a1": BUSY });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await press($("view").querySelector('[data-act="Emp.openModule"]'));
    expect($("view").querySelector("h1").textContent).toBe("My training");
    await stays("oops", BUSY_WORDS);
  });
});

describe("the sync's result (Run sync)", () => {
  test("with something left to do: it stays in the status line - not an 8 s toast", async () => {
    await admin({ [SYNC]: { body: { synced: 3, changed: 1, not_on_roster: 2, unreachable: 1 } } });
    await press($("view").querySelector('[data-act="Adm.sync"]'));
    await wait(200);
    // the "Syncing..." toast gone - no toast is left on the stack (N1512: none goes by a clock)
    expect($("toasts").querySelectorAll(".toast")).toHaveLength(0);
    await stays("say", "Synced 3 employees, 1 change(s) - 2 not on the staff list; "
      + "PhishAwareness could not be asked about 1.");
  });

  test("with nothing left to do: \"done\" - a toast, as before", async () => {
    await admin({ [SYNC]: { body: { synced: 3, changed: 0, not_on_roster: 0, unreachable: 0 } } });
    await press($("view").querySelector('[data-act="Adm.sync"]'));
    await wait(200);
    expect(region("toast")).toBe(withF8("Synced 3 employees, 0 change(s)."));   // the tab's first toast (A56-2)
    expect(region("say")).toBe("");
  });
});
