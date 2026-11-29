// Phase 8, RP3 (the portal page's accessibility review, MEDIUM; older than Phase 8): after a new view, and after an
// action that draws its page again, the focus lands on the new page's h1 - its name - never on the page body (WCAG
// 2.4.3). In each of these the button pressed was destroyed and nothing took the focus: a keyboard user started again
// from the top, a screen reader said nothing. An employee's page and a lesson also name themselves in the tab's title
// (2.4.2) - an employee's page without the person's name (a title goes into the browser's history). Run sync is no
// longer `disabled` while it has the focus (that takes the focus away; the click's own aria-disabled keeps it busy).
// The Security page and the Activity list already did this (their own tests).
import { buttonsIn, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const ADMIN_PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/u1": { body: ANN },
  "GET /api/portal/admin/modules": { body: [MODULE] }, "GET /api/portal/admin/policies": { body: [POLICY] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: false, webhook_url: "", auth_header_name: "",
                                                   auth_header_set: false, system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
};
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => document.querySelector("#view h1");
const button = (label) => buttonsIn($("view")).find((x) => x.textContent.trim() === label);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label) => press(button(label));
// the focus is on the screen's h1, and the h1 says `words`
function focusedOn(words) {
  expect(document.activeElement).not.toBe(document.body);
  expect(document.activeElement).toBe(h1());
  expect(text(h1())).toContain(words);
}
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...ADMIN_PAGES, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}

describe("the administrator's pages", () => {
  test("View: an employee's page, the focus on its h1, its own title; \"<- All employees\" back to the list's h1",
    async () => {
      await admin();
      await tap("Employees");
      await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
      focusedOn("Ann Lee");
      expect(document.title).toBe("Employee - Awareness & Remediation Portal");
      await press([...$("view").querySelectorAll("a")].find((a) => text(a).includes("All employees")));
      focusedOn("Employees");
    });

  test.each([
    ["Assign", "Employees", async () => {
      await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
      await tap("Assign");
    }, "POST /api/portal/admin/employees/u1/assign", { body: { status: "assigned" } }, "Ann Lee"],
    ["Publish policy", "Policies", () => { $("pcTitle").value = "Clean desk"; return tap("Publish policy"); },
     "POST /api/portal/admin/policies", { body: { assigned_remediation_to: 0 } }, "Policies"],
    ["Upload & publish", "Policies", () => {
      $("puTitle").value = "Data handling";
      Object.defineProperty($("puFile"), "files", { value: [new File(["%PDF-1.4"], "policy.pdf")] });
      return tap("Upload & publish");
    }, "POST /api/portal/admin/policies/upload", { body: { assigned_remediation_to: 0 } }, "Policies"],
    ["Retire (a policy)", "Policies", () => tap("Retire"), "DELETE /api/portal/admin/policies/p1", { body: {} },
     "Policies"],
    ["Create module", "Modules", () => { $("mKey").value = "remediation-desk"; $("mTitle").value = "Clean desk";
                                         return tap("Create module"); },
     "POST /api/portal/admin/modules", { body: {} }, "Training modules"],
    ["Retire (a module)", "Modules", () => tap("Retire"), "DELETE /api/portal/admin/modules/m1", { body: {} },
     "Training modules"],
    ["Save (ticketing)", "Ticketing", () => tap("Save"), "PUT /api/portal/admin/ticket-config", { body: {} },
     "Ticketing integration"],
    ["Send test ticket", "Ticketing", () => tap("Send test ticket"), "POST /api/portal/admin/ticket-config/test",
     { body: { ok: true } }, "Ticketing integration"],
    ["Save connection", "Settings", () => tap("Save connection"), "PUT /api/portal/admin/settings", { body: {} },
     "Settings"],
    ["Save policy (settings)", "Settings", () => tap("Save policy"), "PUT /api/portal/admin/settings", { body: {} },
     "Settings"],
  ])("%s on %s: the page drawn again, the focus on its h1", async (_, page, act, key, answer, words) => {
    await admin({ [key]: answer });
    await tap(page);
    await act();
    expect(server.sent(key)).toHaveLength(1);
    focusedOn(words);
  });

  test("Run sync: never disabled while it has the focus; the overview drawn again, the focus on its h1", async () => {
    let sent = null;
    await admin({ "POST /api/portal/admin/sync": () => {
      sent = $("view").querySelector('[data-act="Adm.sync"]');
      return { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } };
    } });
    const sync = $("view").querySelector('[data-act="Adm.sync"]');
    sync.focus();
    sync.click();
    expect([sync.disabled, document.activeElement]).toEqual([false, sync]);         // busy, and still focused
    expect(sync.getAttribute("aria-disabled")).toBe("true");
    await wait(200);
    expect(sent).toBe(sync);
    focusedOn("Overview");
  });
});

describe("the employee's pages", () => {
  const LESSON = { body: {
    module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null,
              resource_url: null, lesson_html: "<p>Lesson.</p>" },
    questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }], unlocked: true,
    watched_seconds: 60 } };
  const PASSED = { body: { results: [{ correct_index: 1, explanation: "" }], passed: true, restudy_required: false,
                           attempts_left: 2, correct: 1, total: 1, score: 1, pass_threshold: 0.7 } };
  const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                      module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
  const POLICY_E = (acknowledged) => ({ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>",
                                        file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
  async function employee(routes = {}, options = {}) {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/assignments": { body: ASSIGNED },
                            "GET /api/portal/policies": { body: [POLICY_E(false)] },
                            "GET /api/portal/assignments/a1": LESSON, ...routes });
    const page = loadPortal(options);
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
  }
  const rail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name);

  test("Start: the lesson, the focus on its h1, its own title; \"<- Back to my training\" back to that page's h1",
    async () => {
      await employee();
      await press($("view").querySelector('[data-act="Emp.openModule"]'));
      focusedOn("USB safety");
      expect(document.title).toBe("USB safety - Awareness & Remediation Portal");
      await press([...$("view").querySelectorAll("a")].find((a) => text(a).includes("Back to my training")));
      focusedOn("My training");
    });

  test("a passed knowledge check's \"Back to my training\": that page's h1", async () => {
    await employee({ "POST /api/portal/assignments/a1/exam": PASSED });
    await press($("view").querySelector('[data-act="Emp.openModule"]'));
    document.querySelector('input[name="q0"][value="1"]').checked = true;
    await tap("Submit answers");
    await tap("Back to my training");
    focusedOn("My training");
  });

  test("I have read and agree: the Policies page drawn again, the focus on its h1", async () => {
    await employee({ "POST /api/portal/policies/p1/ack": { body: { status: "acknowledged" } } });
    await press(rail("Policies"));
    server.on("GET /api/portal/policies", { body: [POLICY_E(true)] });
    await tap("I have read and agree");
    focusedOn("Policies");
  });

  test("on a phone, a page refused while the two-step page holds the dashboard: the focus on that page's h1",
    async () => {
      const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
                     "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
      await employee({ "GET /api/portal/two-step": { body: { recovery_codes_left: 3 } },
                       "POST /api/portal/two-step/recovery-codes": { body: { recovery_codes: CODES } } },
                     { phone: true });
      $("menuBtn").click();
      await press(rail("Two-step sign-in"));
      await tap("Make new recovery codes");
      document.querySelector("#empbody form input").value = "123456";
      await press(document.querySelector('#empbody form button[type="submit"]'));
      $("menuBtn").click();                                           // the drawer, while the new codes are shown
      await press(rail("My training"));                               // refused: the codes are shown this once
      expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(false);
      focusedOn("Two-step sign-in");
    });
});
