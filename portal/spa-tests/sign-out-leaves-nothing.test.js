// The final security review's screens-4: after Sign out the page still held the last person's data. Their training,
// risk band and score stayed in the page's memory, and Emp.render('training') typed in the browser's developer tools
// drew them again without a request; a dialog once opened (Forget, an administrator's Reset, Review, Allow, Remove)
// was closed with its words in the page's HTML: a device and its network, an employee's address. On a shared computer
// the next person has that tab. Nothing of it stays now, whichever way the account leaves the tab.
import {
  MIN, buttonsIn, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const EMP_SESSION = "GET /api/portal/auth/session", ADM_SESSION = "GET /api/portal/admin/auth/session";
const AT = "2026-12-21T08:15:00+00:00";
const NETWORK = "203.0.113.0/24", PERSON = "ann@example.test";
const OVER = { idle: signedOut("idle", "You were signed out after 30 minutes without activity."),
               other: { status: 409, body: { detail: "Another account is signed in.", code: "other_account" } } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2026-12-22T09:00:00Z"));
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const html = () => document.documentElement.outerHTML;
async function tap(label, root = $("view")) {
  const b = buttonsIn(root).find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// the ways an account leaves the tab; each ends on a screen that names nobody
const WAYS = [
  ["Sign out", async () => { $("logoutBtn").click(); await wait(200); }, "How would you like to continue?"],
  ["the server ends the session", async (kind) => { server.on(kind, OVER.idle); await wait(MIN + 200); },
    "You are signed out"],
  ["another account signs in at this browser", async (kind) => { server.on(kind, OVER.other); await wait(MIN + 200); },
    "Signed in to another account"],
  ["an email's link is opened in the tab", async () => {
    server.on("POST /api/portal/account/link/inspect", { body: { purpose: "reset", email: "next@example.test" } });
    window.history.replaceState(null, "", "/#link=reset-token");
    window.dispatchEvent(new Event("hashchange"));
    await wait(200);
  }, "Choose a new password"],
];

describe.each(WAYS)("an employee's page, %s", (_, leave, screen) => {
  const TASK = { id: "a1", reason: "phishing_failure", status: "assigned", watched_seconds: 0, attempts: 0, best_score: 0,
    assigned_at: AT, completed_at: null, unlocked: false, module: { key: "k", title: "After a payroll phish",
      kind: "remediation", level: 1, min_seconds: 60, description: "Look twice." } };
  const HELD = [PERSON, "91.5", "Critical", "In-person awareness required", TASK.module.title, NETWORK, "Firefox"];
  async function used() {
    server = portalServer({ [EMP_SESSION]: session(),
      ...employeePages({ status: "flagged", needs_inperson: true, outstanding_count: 1, risk: { band: "Critical", hrs: 91.5 } }),
      "GET /api/portal/assignments": { body: [TASK] },
      "GET /api/portal/security": { body: { unfinished: [], sign_ins: [], events: [], wrong_passwords: [],
        sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: NETWORK, signed_in_at: AT, last_seen_at: AT }],
        devices: [{ id: "d1", browser: "Firefox", network: NETWORK, first_seen_at: AT, last_seen_at: AT }] } },
      "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    for (const words of HELD.slice(0, 5)) expect(html()).toContain(words);
    await tap("Security");
    await tap("Forget");
    await tap("Cancel", $("forget-dlg"));
    expect($("forget-dlg").textContent).toContain(NETWORK);
  }

  test("nothing of the person stays in the page, and nothing draws it again", async () => {
    await used();
    await leave(EMP_SESSION);
    expect(document.querySelector("h1").textContent).toBe(screen);
    expect(HELD.filter((words) => html().includes(words))).toEqual([]);
    // what the browser's developer tools reach: there is nobody to draw
    for (const name of ["training", "policies", "security"]) expect(() => page.Emp.render(name), name).toThrow();
    expect(HELD.filter((words) => html().includes(words))).toEqual([]);
  });

  test("a page chosen there asks the server first", async () => {
    await used();
    await leave(EMP_SESSION);
    server.on("GET /api/portal/me", OVER.idle);
    const asked = server.sent("GET /api/portal/me").length;
    await page.Emp.tab("training");
    await wait(200);
    expect(server.sent("GET /api/portal/me")).toHaveLength(asked + 1);
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
  });
});

// (a sign-out dropped them already - 6c's C4; a link's page did not)
test("recovery codes on screen when an email's link is opened cannot be saved afterwards", async () => {
  URL.createObjectURL = vi.fn(() => "blob:codes");
  try {
    server = portalServer({ [EMP_SESSION]: session(), ...employeePages(),
      "GET /api/portal/two-step": { body: { recovery_codes_left: 10 } },
      "POST /api/portal/two-step/recovery-codes": { body: { recovery_codes: ["AAAA-BBBB-CC", "DDDD-EEEE-FF"] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await tap("Two-step sign-in");
    await tap("Make new recovery codes");
    $("ts-renew").value = "123456";
    $("ts-renew").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(html()).toContain("AAAA-BBBB-CC");
    await WAYS.at(-1)[1]();
    expect(html()).not.toContain("AAAA-BBBB-CC");
    page.Emp.downloadCodes();
    expect(URL.createObjectURL).not.toHaveBeenCalled();
  } finally {
    delete URL.createObjectURL;
  }
});

describe.each(WAYS)("an administrator's page, %s", (_, leave, screen) => {
  const ANN = { id: "e1", email: PERSON, full_name: "Ann Lee", department: "Finance", job_title: "Clerk", status: "active",
    hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false, onboarded: true, two_step: true,
    assignments: [] };
  const US = { code: "US", name: "United States (US)" };
  const ENTRY = { id: "r1", account: PERSON, kind: "blocked_country", high: true, browser: "Firefox", network: NETWORK,
    at: AT, count: 1, reviewed_at: null, reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] },
    allowances: [{ id: "a1", scope: "listed", countries: ["US"], until: "2026-12-30T22:59:59+00:00", granted_by: "boss2@acme.test" }] };

  test("no dialog keeps an employee's address, device or network", async () => {
    server = portalServer({ [ADM_SESSION]: session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" }),
      "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                                  pending_escalations: [] } },
      "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/e1": { body: ANN },
      "GET /api/portal/admin/modules": { body: [] }, "GET /api/portal/admin/activity": { body: [] },
      "GET /api/portal/admin/activity/review": { body: { entries: [ENTRY] } },
      "POST /api/portal/admin/auth/logout": { body: { status: "signed_out" } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await tap("Employees");
    await tap("View");
    await tap("Reset two-step sign-in");
    await tap("Cancel", $("reset-dlg"));
    await tap("Activity");
    for (const [button, dialog] of [["Mark reviewed", "review-dlg"], ["Allow until", "allow-dlg"], ["Remove", "remove-dlg"]]) {
      await tap(button);
      expect($(dialog).open, button).toBe(true);
      await tap("Cancel", $(dialog));
    }
    const dialogs = ["reset-dlg", "review-dlg", "allow-dlg", "remove-dlg"];
    for (const id of dialogs) expect($(id).textContent, id).toContain(PERSON);
    await leave(ADM_SESSION);
    expect(document.querySelector("h1").textContent).toBe(screen);
    expect([PERSON, NETWORK, "boss2@acme.test", "Ann Lee"].filter((words) => html().includes(words))).toEqual([]);
    for (const id of dialogs) expect($(id).innerHTML, id).toBe("");
  });
});
