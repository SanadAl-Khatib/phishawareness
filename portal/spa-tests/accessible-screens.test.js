// Phase 8, the portal plan's item 15: axe-core checks every screen of the page as it is drawn - the start page, the
// sign-in cards and their steps, a link's page, the employee's pages and a lesson, the administrator's pages, the end
// screens, the dialogs and the phone's open drawer - in both palettes (jsdom draws no colour: what a green run here
// does not cover is in axe.js; palettes.test.js checks the colours themselves).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { MIN, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait, buttonsIn } from
  "./harness.js";
import { expectAccessible } from "./axe.js";

const INDEX = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "index.html"), "utf-8");
const T0 = Date.parse("2026-11-19T09:00:00Z");
const AT = "2026-11-19T08:15:00+00:00";
const EARLY = "2026-09-02T07:05:00+00:00";
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const EMAIL = "ann@example.test";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
// the employee's pages, each with something in it
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
const LESSON = { body: { module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60,
                                   video_embed_url: null, resource_url: "https://www.example.test/usb",
                                   lesson_html: "<p>Never plug in a USB stick you found.</p>" },
                         questions: [{ text: "Found a USB stick?", choices: ["Plug it in", "Hand it in"] }],
                         unlocked: true, watched_seconds: 60 } };
const EMP_POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acknowledged: false,
                     body_html: "<p>Use the systems well.</p>", file_name: null };
const HISTORY = [{ module: "USB safety", score: 0.8, passed: true, attempted_at: AT }];
const SECURITY = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: EARLY, last_seen_at: AT }],
  sign_ins: [{ browser: "Firefox", network: "203.0.113.0/24", at: AT, ended: null }],
  events: [{ kind: "new_device", browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1 }],
  wrong_passwords: [{ browser: "curl", network: "192.0.2.0/24", at: AT, count: 7 }],
};
const EMPLOYEE = {
  ...employeePages({ outstanding_count: 1, unacked_policies: 1 }),
  "GET /api/portal/assignments": { body: ASSIGNED },
  "GET /api/portal/assignments/a1": LESSON,
  "GET /api/portal/policies": { body: [EMP_POLICY] },
  "GET /api/portal/history": { body: HISTORY },
  "GET /api/portal/two-step": { body: { recovery_codes_left: 10 } },
  "GET /api/portal/security": { body: SECURITY },
};
// the administrator's pages, each with something in it
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "u1", full_name: "Ann Lee", email: EMAIL, job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 1, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true,
              assignments: [{ id: "a1", module: "USB safety", reason: "manual", status: "assigned", best_score: 0 }] };
const ENTRY = { id: "e1", account: EMAIL, kind: "blocked_country", high: true, browser: "Firefox",
                network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null, reviewed_by: null, note: null,
                country: { files: US, lookup: null, outside: [US] },
                allowances: [{ id: "x1", scope: "listed", countries: ["US"], until: "2026-11-27T00:00:00+00:00",
                               granted_by: "boss2@acme.test" }] };
const ADMIN_PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: { active: 1 }, employees: 1, modules: 1,
                                              flagged: [{ full_name: "Ann Lee", email: EMAIL, band: "High",
                                                          elevated_since: AT }],
                                              recent_tickets: [{ event: "flagged", user_email: EMAIL, ok: true,
                                                                 status_code: 200, created_at: AT }],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] },
  "GET /api/portal/admin/employees/u1": { body: ANN },
  "GET /api/portal/admin/modules": { body: [{ id: "m1", key: "remediation-usb", title: "USB safety",
                                              kind: "remediation", level: 1, questions: 3, min_seconds: 60,
                                              active: true }] },
  "GET /api/portal/admin/policies": { body: [{ id: "p1", title: "Acceptable use", version: "1.0", acks: 0,
                                               of_users: 1, triggers_remediation: false, active: true,
                                               file_name: null }] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: false, webhook_url: "", auth_header_name: "",
                                                   auth_header_set: false, system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [{ event: "flagged", user_email: EMAIL, ok: false, status_code: 500,
                                              response_snippet: "Down", created_at: AT }] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
  "GET /api/portal/admin/activity": { body: [{ at: AT, subject_email: EMAIL, actor_email: "boss@acme.test",
                                               action: "reset_two_step", detail: { sessions_ended: 1 } }] },
  "GET /api/portal/admin/activity/review": { body: { entries: [ENTRY], time_zone: null } },
};
const PALETTES = [["dark", false], ["light", true]];
let server = null;
let page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent.trim();
const button = (text, root = $("view")) => buttonsIn(root).find((b) => b.textContent.trim() === text);
async function tap(text, root) {
  const b = button(text, root);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();
  b.click();
  await wait(200);
}
// a page of the rail - its name, and the count beside it (Policies: those to acknowledge)
async function choose(name) {
  const b = [...$("sideNav").querySelectorAll("button")].find((x) => x.textContent.trim().startsWith(name));
  if (!b) throw new Error(`no page "${name}"`);
  b.click();
  await wait(200);
}
function submit(values = {}, form = $("view").querySelector("form")) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
function open(routes, prefersLight, more = {}) {
  server = portalServer(routes);
  page = loadPortal({ prefersLight, ...more });
  page.App.boot();
  return page;
}
// the password step's yes: the unfinished sign-in's cookies come with it
const begins = (next) => () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: { next, email: EMAIL, expires_at: new Date(T0 + 5 * MIN).toISOString() } };
};

describe("the check itself", () => {
  test("fails on a field without a name, and passes it named", async () => {
    loadPortal();
    $("view").innerHTML = '<h1>Page</h1><input type="text">';
    await expect(expectAccessible()).rejects.toThrow(/label/);
    $("view").innerHTML = '<h1>Page</h1><label for="f">Name</label><input id="f" type="text">';
    await expectAccessible();
  });

  test("the page file names its language - the check leaves html-has-lang to this test", () => {
    expect(INDEX).toMatch(/<html lang="en">/);
    expect(INDEX).toMatch(/<title>[^<]+<\/title>/);
  });
});

describe.each(PALETTES)("the %s palette", (palette, prefersLight) => {
  test("the start page and the four sign-in cards", async () => {
    open({ [EMP_SESSION]: signedOut() }, prefersLight);
    await wait(200);
    expect(document.documentElement.dataset.theme).toBe(palette);
    expect(h1()).toBe("How would you like to continue?");
    await expectAccessible();
    page.App.enter("employee");
    await wait(200);
    expect(h1()).toBe("Sign in");
    await expectAccessible();
    for (const [tab, words] of [["register", "Create your account"], ["forgot", "Forgot your password?"]]) {
      page.Emp.authScreen(tab);
      expect(h1()).toBe(words);
      await expectAccessible();
    }
    page.Adm.authScreen();
    expect(h1()).toBe("Administrator sign in");
    await expectAccessible();
  });

  test("the sign-in's code step, a recovery code instead, the set-up of an app and the recovery codes", async () => {
    open({ [EMP_SESSION]: [signedOut(), session()], "POST /api/portal/auth/login": begins("code"),
           ...employeePages() }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    await submit({ le: EMAIL, lp: "correct horse battery staple" });
    expect(h1()).toBe("Enter your code");
    await expectAccessible();
    await tap("Use a recovery code");
    await expectAccessible();
    unloadPortal();
    const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
    const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF"];
    open({ [EMP_SESSION]: [signedOut(), session()], "POST /api/portal/auth/login": begins("set_up"),
           "POST /api/portal/auth/totp/start": { body: KEY },
           "POST /api/portal/auth/totp/confirm": { body: { user: employeePages()["GET /api/portal/me"].body,
                                                            signed_in_until: new Date(T0 + 8 * 60 * MIN).toISOString(),
                                                            recovery_codes: CODES } },
           ...employeePages() }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    await submit({ le: EMAIL, lp: "correct horse battery staple" });
    await expectAccessible();
    await submit({ su: "123456" });
    expect(h1()).toBe("Save your recovery codes");
    await expectAccessible();
  });

  test("a link's page: choose a password", async () => {
    window.location.hash = "#link=tok-123";
    open({ "POST /api/portal/account/link/inspect": { body: { purpose: "reset", email: EMAIL } } }, prefersLight);
    await wait(200);
    expect(h1()).toBe("Choose a new password");
    await expectAccessible();
    window.location.hash = "";
  });

  test("the employee's five pages and a lesson with its knowledge check", async () => {
    open({ [EMP_SESSION]: session(), ...EMPLOYEE }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    expect(h1()).toBe("My training");
    await expectAccessible();
    for (const name of ["Policies", "History", "Two-step sign-in", "Security"]) {
      await choose(name);
      expect(h1()).toBe(name);
      await expectAccessible();
    }
    await choose("My training");
    $("view").querySelector('[data-act="Emp.openModule"]').click();
    await wait(200);
    expect(h1()).toContain("USB safety");
    await expectAccessible();
  });

  test("the administrator's eight pages", async () => {
    open({ [ADM_SESSION]: session(ADMIN), ...ADMIN_PAGES }, prefersLight);
    page.App.enter("admin");
    await wait(200);
    expect(h1()).toBe("Overview");
    await expectAccessible();
    for (const name of ["Employees", "Policies", "Modules", "Ticketing", "Settings", "Activity"]) {
      await tap(name);
      expect(h1()).toBe(name);
      await expectAccessible();
    }
    await tap("Employees");
    await tap("View", $("admbody").querySelector("tbody tr"));
    expect(h1()).toBe("Ann Lee");
    await expectAccessible();
  });

  test("the end screens: signed out by the server, another account, a sign-in that could not be checked", async () => {
    open({ [EMP_SESSION]: session(), ...employeePages(),
           "GET /api/portal/history": signedOut("idle", "You were signed out after 30 minutes without activity.") },
         prefersLight);
    page.App.enter("employee");
    await wait(200);
    await tap("History");
    expect(h1()).toBe("You are signed out");
    await expectAccessible();
    unloadPortal();
    open({ [EMP_SESSION]: session(), ...employeePages(),
           "GET /api/portal/history": { status: 409, body: { detail: "This browser is now signed in to another account.",
                                                              code: "other_account" } } }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    await tap("History");
    expect(h1()).toBe("Signed in to another account");
    await expectAccessible();
    unloadPortal();
    open({ [EMP_SESSION]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } },
         prefersLight);
    page.App.enter("employee");
    await wait(200);
    expect(h1()).toBe("Your sign-in could not be checked");
    await expectAccessible();
  });

  test("the employee's four dialogs: Still there?, the code to go on, Forget, This wasn't me", async () => {
    open({ [EMP_SESSION]: session({ idleMin: 3 }), ...EMPLOYEE }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    await wait(MIN + 1000);
    expect($("still").open).toBe(true);
    await expectAccessible();
    unloadPortal();
    const paused = { status: 401, body: { detail: "You are signing in from a new network - type your code to go on.",
                                          code: "confirm_again" } };
    open({ [EMP_SESSION]: session(), ...EMPLOYEE, "GET /api/portal/me": [paused, EMPLOYEE["GET /api/portal/me"]] },
         prefersLight);
    page.App.enter("employee");
    await wait(200);
    expect($("confirm-h").textContent).toBe("Type your code to go on");
    await expectAccessible();
    unloadPortal();
    open({ [EMP_SESSION]: session(), ...EMPLOYEE }, prefersLight);
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
    await tap("Forget");
    expect($("forget-dlg").open).toBe(true);
    await expectAccessible();
    await tap("Cancel", $("forget-dlg"));
    await tap("This wasn't me");
    expect($("wasnt-dlg").open).toBe(true);
    await expectAccessible();
  });

  test("the administrator's four dialogs: Reset two-step sign-in, Mark reviewed, Allow until, Remove", async () => {
    open({ [ADM_SESSION]: session(ADMIN), ...ADMIN_PAGES }, prefersLight);
    page.App.enter("admin");
    await wait(200);
    await tap("Employees");
    await tap("View", $("admbody").querySelector("tbody tr"));
    await tap("Reset two-step sign-in");
    expect($("reset-dlg").open).toBe(true);
    await expectAccessible();
    await tap("Cancel", $("reset-dlg"));
    await tap("Activity");
    for (const [label, id] of [["Mark reviewed", "review-dlg"], ["Allow until", "allow-dlg"], ["Remove", "remove-dlg"]]) {
      await tap(label);
      expect($(id).open).toBe(true);
      await expectAccessible();
      await tap("Cancel", $(id));
    }
  });

  test("the phone's drawer, open", async () => {
    open({ [EMP_SESSION]: session(), ...employeePages() }, prefersLight, { phone: true });
    page.App.enter("employee");
    await wait(200);
    $("menuBtn").click();
    await wait(200);
    expect($("menuBtn").getAttribute("aria-expanded")).toBe("true");
    await expectAccessible();
  });
});
