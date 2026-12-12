// Phase 8, the code review's C-3 (after item 6), with its siblings: the read that draws a change's page again can be
// the one that finds the sign-in ended (401) or the browser now signed in to another account (409) - that screen then
// says why, in its own alert. Run sync, "I have read and agree", the reset of an employee's two-step sign-in, the
// Activity page's changes and the Security page's End and Forget said nothing of what they had done; "Send test
// ticket" said its result in the line - which cancelled that screen's own alert. Now what the change's own answer said
// is said even then, as a toast - the one channel that leaves that alert in place: a toast as before stays a toast;
// words that would have stayed in a line stayed 8 s, the page's longest toast (N1215) - since N1512 every toast stays
// until it is dismissed (toasts-stay.test.js).
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
  withF8 } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/u1": { body: ANN },
  "GET /api/portal/admin/modules": { body: [MODULE] }, "GET /api/portal/admin/policies": { body: [POLICY] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                   auth_header_name: "", auth_header_set: false,
                                                   system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
  "GET /api/portal/admin/activity": { body: [] },
  "POST /api/portal/admin/auth/logout": { status: 204 },
};
const REVIEW = "GET /api/portal/admin/activity/review";
const AT = "2026-11-19T08:15:00+00:00";
const ENTRY = { id: "e1", account: "ann@example.test", kind: "new_device", high: false, browser: "Firefox",
                network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null, reviewed_by: null, note: null,
                country: null, allowances: [] };
const SECURITY = "GET /api/portal/security";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [], sign_ins: [], events: [], wrong_passwords: [],
};
// the two ends a read can meet: the screen drawn, the words of its own alert - and whether what the change did is said
// there: only on the end screen the server's end drew (N1817 - the security review's S56b-2); "Signed in to another
// account" is another person's browser now: nothing of it there
const ENDS = [
  ["ended (401)", signedOut("idle", "Ended for idling."), "You are signed out", "Ended for idling.", true],
  ["another account (409)", { status: 409, body: { detail: "This browser is now signed in to another account.",
                                                    code: "other_account" } },
   "Signed in to another account", "This browser is now signed in to another account.", false],
];
let server;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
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
const tap = (label, root = $("view")) => press(buttonsIn(root).find((b) => text(b) === label || text(b)
  .startsWith(`${label},`)));
const view = () => press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
const submit = (id) => $(id).querySelector("form").dispatchEvent(new Event("submit", { cancelable: true,
                                                                                     bubbles: true }));
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function employee(routes = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                          "GET /api/portal/policies": { body: [{ id: "p1", title: "Acceptable use", version: "1.0",
                                                                 body_html: "<p>Text.</p>", file_name: null,
                                                                 acknowledged: false, acknowledged_at: null }] },
                          [SECURITY]: { body: LISTS }, "POST /api/portal/auth/logout": { status: 204 }, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
// that screen with its own alert, the change's words in the toast and nothing in the status line - and long after,
// the words still there: every toast stays until it is dismissed (N1512; `stays` - words that would have stayed in a
// line - stayed 8 s, a toast as before went in 2.6 s)
async function said([, , h1, alert, there], words) {
  // not on "Signed in to another account" (N1817); on the end screen the first toast since the end: with how to
  // reach its Dismiss (A56-2, N1959)
  const heard = there ? withF8(words) : "";
  await wait(200);
  expect(text($("view").querySelector("h1"))).toBe(h1);
  expect([region("oops"), region("toast"), region("say")]).toEqual([alert, heard, ""]);
  expect($("toasts").children).toHaveLength(there ? 1 : 0);
  await wait(10_000);                              // past the 8 s that was the page's longest toast
  expect([region("oops"), region("toast")]).toEqual([alert, heard]);
}

const RESET_WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
  + "again at their next sign-in.";
// a reset that goes through; `again`: the answer to the read of the employee's page after it
async function reset(again) {
  await admin({ "POST /api/portal/admin/employees/u1/reset-two-step": { body: { id: "u1", email: ANN.email,
                                                                                 two_step: false } } });
  await tap("Employees");
  await view();
  server.on("GET /api/portal/admin/employees/u1", again);
  await tap("Reset two-step sign-in");
  $("rc").value = "123456";
  $("rc").focus();
  submit("reset-dlg");
}

// each change: how its page is reached, how it is pressed, its answer, what it says, the read that draws its page
// again - and whether its words would have stayed in a line
const CHANGES = [
  ["Retire (a policy)", () => tap("Policies"), () => tap("Retire"), "DELETE /api/portal/admin/policies/p1", {},
   "Policy retired.", "GET /api/portal/admin/policies", false],
  ["Retire (a module)", () => tap("Modules"), () => tap("Retire"), "DELETE /api/portal/admin/modules/m1", {},
   "Module retired.", "GET /api/portal/admin/modules", false],
  ["Save (ticketing)", () => tap("Ticketing"), () => tap("Save"), "PUT /api/portal/admin/ticket-config", {},
   "Ticketing saved.", "GET /api/portal/admin/ticket-config", false],
  ["Save policy (settings)", () => tap("Settings"), () => tap("Save policy"), "PUT /api/portal/admin/settings", {},
   "Settings saved.", "GET /api/portal/admin/settings", false],
  ["Assign", async () => { await tap("Employees"); await view(); }, () => tap("Assign"),
   "POST /api/portal/admin/employees/u1/assign", { status: "assigned" }, "Module assigned.",
   "GET /api/portal/admin/employees/u1", false],
  ["Run sync, all done", async () => {}, () => press($("view").querySelector('[data-act="Adm.sync"]')),
   "POST /api/portal/admin/sync", { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 },
   "Synced 1 employees, 0 change(s).", "GET /api/portal/admin/overview", false],
  ["Run sync, something left to do", async () => {}, () => press($("view").querySelector('[data-act="Adm.sync"]')),
   "POST /api/portal/admin/sync", { synced: 3, changed: 1, not_on_roster: 2, unreachable: 1 },
   "Synced 3 employees, 1 change(s) - 2 not on the staff list; PhishAwareness could not be asked about 1.",
   "GET /api/portal/admin/overview", true],
  ["Send test ticket, sent", () => tap("Ticketing"), () => tap("Send test ticket"),
   "POST /api/portal/admin/ticket-config/test", { ok: true }, "Test ticket sent.",
   "GET /api/portal/admin/ticket-config", true],
  ["Send test ticket, failed", () => tap("Ticketing"), () => tap("Send test ticket"),
   "POST /api/portal/admin/ticket-config/test", { ok: false, reason: "timeout" }, "Test ticket failed: timeout",
   "GET /api/portal/admin/ticket-config", true],
];

describe.each(ENDS)("the read after a change finds the sign-in %s: what the change did is said on the end screen "
  + "only (C-3; N1817)",
  (...end) => {
    test.each(CHANGES)("%s", async (_, go, act, key, answer, words, read) => {
      await admin({ [key]: { body: answer } });
      await go();
      server.on(read, end[1]);
      await act();
      await said(end, words);
    });

    test("the reset of an employee's two-step sign-in", async () => {
      await reset(end[1]);
      await said(end, RESET_WORDS);
    });

    test("Mark reviewed (the Activity page's changes)", async () => {
      await admin({ [REVIEW]: [{ body: { entries: [ENTRY], time_zone: null } }, end[1]],
                    "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "reviewed" } } });
      await tap("Activity");
      await tap("Mark reviewed");
      submit("review-dlg");
      await said(end, "Marked as reviewed. It is on the Reviewed list now.");
    });

    test("I have read and agree", async () => {
      await employee({ "POST /api/portal/policies/p1/ack": { body: { status: "acknowledged" } } });
      await tap("Policies");
      server.on("GET /api/portal/me", end[1]);
      await tap("I have read and agree");
      await said(end, "Policy acknowledged.");
    });

    test.each([["ended", { body: {} }, "That sign-in has ended."],
               ["gone meanwhile (404)", { status: 404, body: { detail: "That sign-in had already ended." } },
                "That sign-in had already ended."]])(
      "End on the Security page: %s", async (__, answer, words) => {
        await employee({ "POST /api/portal/security/sessions/s2/end": answer });
        await tap("Security");
        server.on(SECURITY, end[1]);
        await tap("End");
        await said(end, words);
      });
  });

// (it pinned "nothing said there" - FX132's rule, written before item 16 (g); since the re-review's C-1 / A-3 what the
// reset did is said in the toast, as for a page left before the answer: nothing drawn, read or focused there)
test("a reset whose page is left while it is read again - the sign-in still on: its words in the toast (C-1, A-3)",
  async () => {
    const held = deferred();
    await reset(() => held.promise);
    await wait(200);
    await tap("Policies");
    held.resolve({ body: { ...ANN, two_step: false } });
    await wait(400);
    expect(text($("view").querySelector("h1"))).toBe("Policies");
    // the sign-in's first toast: with how to reach its Dismiss (A56-2, N1959)
    expect([region("say"), region("oops"), region("toast")]).toEqual(["", "", withF8(RESET_WORDS)]);
  });
