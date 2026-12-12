// Phase 8, chat 57 - the portal's twin of the console's F56c-1, with the confirming review's rule F57-1 (N2107). Safari
// on a Mac and an iPhone, and Firefox on macOS, give a clicked or tapped button no focus: the focus stays on the page
// body - or goes to the nearest ancestor that can take it (`main`, the skip link's target; a table's box). A portal
// dialog kept THAT as its opener: closed, the focus went back to nothing (or to `main`) - the person's place lost. Now
// the control a click was on is kept until the page's next task (heard in the document's capture phase), and a dialog
// opened in that task takes it as its opener when the focus sits on the page body or on an ancestor of it. A dialog
// opened in a later task (a request's answer, a timer) takes nothing from it.
import process from "node:process";
import { buttonsIn, employeePages, loadPortal, portalServer, pressEscape, session, unloadPortal, wait }
  from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const AT = "2026-12-05T08:15:00+00:00";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const US = { code: "US", name: "United States (US)" };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-12-12T00:00:00+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null,
                                 reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] },
                                 allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const REVIEW = "GET /api/portal/admin/activity/review";
const ADMIN_PAGES = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/u1": { body: ANN },
  "GET /api/portal/admin/activity": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  [REVIEW]: list(entry()),
};
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
  sign_ins: [], events: [], wrong_passwords: [],
};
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
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
async function tap(label, root) {
  const b = button(label, root);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
  return b;
}
async function admin() {
  server = portalServer(ADMIN_PAGES);
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function employee() {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/security": { body: LISTS } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Security");
}

// [the dialog's opener, whose page, how its page is reached, the dialog]
const OPENERS = [
  ["Mark reviewed", "admin", async () => { await tap("Activity", $("sideNav")); }, "review-dlg"],
  ["Allow until", "admin", async () => { await tap("Activity", $("sideNav")); }, "allow-dlg"],
  ["Remove", "admin", async () => {
    server.on(REVIEW, [list(entry()), list(entry({ allowances: [LISTED] }))]);
    await tap("Activity", $("sideNav"));
    await tap("Allowed");
  }, "remove-dlg"],
  ["Reset two-step sign-in", "admin", async () => {
    await tap("Employees", $("sideNav"));
    await tap("View", $("admbody"));
  }, "reset-dlg"],
  ["Forget", "employee", async () => {}, "forget-dlg"],
  ["This wasn't me", "employee", async () => {}, "wasnt-dlg"],
];
// where the browser leaves the focus when a click gives the button none: the page body, or the nearest ancestor
// that can take it - `main` (tabindex -1) holds every page
const WHERE = [
  ["the page body", () => document.activeElement.blur()],
  ["main, the nearest ancestor that can take it", () => $("main").focus()],
];
const CASES = OPENERS.flatMap((o) => WHERE.map(([where, put]) => [o[0], where, o[1], o[2], o[3], put]));

describe("a dialog opened by a click that gave its button no focus: closed, the focus is back on that button", () => {
  test.each(CASES)("%s - the focus on %s", async (label, _, who, reach, id, put) => {
    if (who === "admin") await admin();
    else await employee();
    await reach();
    const opener = button(label);
    put();
    opener.click();
    await wait(200);
    expect($(id).open).toBe(true);
    pressEscape();
    expect($(id).open).toBe(false);
    expect(document.activeElement).toBe(opener);
  });
});

describe("the click is heard before any handler (the document's capture phase)", () => {
  test("a dialog opened by a listener on its button itself - before the page's own, on the document - takes that "
    + "button too", async () => {
    await admin();
    await tap("Activity", $("sideNav"));
    const opener = button("Mark reviewed");
    opener.addEventListener("click", (ev) => { ev.stopPropagation(); page.Adm.askReview("e1"); });
    document.activeElement.blur();
    opener.click();
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    pressEscape();
    expect(document.activeElement).toBe(opener);
  });
});

describe("a dialog opened in a later task takes nothing from an earlier click", () => {
  test("a click on the screen's heading, then Mark as reviewed? opened after the page's next task: closed, the "
    + "focus is not given to the heading", async () => {
    await admin();
    await tap("Activity", $("sideNav"));
    const heading = $("view").querySelector("h1");
    expect(heading.getAttribute("tabindex")).toBe("-1");
    document.activeElement.blur();
    heading.click();
    await wait(1);
    page.Adm.askReview("e1");
    expect($("review-dlg").open).toBe(true);
    pressEscape();
    expect(document.activeElement).not.toBe(heading);
  });
});
