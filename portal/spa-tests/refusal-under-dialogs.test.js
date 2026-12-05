// Phase 8, the small re-review's A-6 (accessibility - lead L4's second half): A-1's line - a refusal of a change said
// under the control pressed, in sight where the person looks - was built into `fail` / `failNamed` only, so three
// failures of a change were still said only in the alert line at the page's top, often a screen above the control:
// the Security page's End refused (busy, no answer) - End is in its second list, on a phone below the fold; Settings'
// "Test connection" when the server answers that the test failed (a 200 with ok: false) - the button at the first
// card's foot; and a dialog closed before its refusal came (Mark reviewed, Allow until, Remove - FX20: Chrome's close
// watcher closes it at a second Escape) - the focus back on the row's button, far down a long list. The same holds for
// the page's other three dialogs, checked in the code (N1960): Forget this device, "This wasn't me" and the reset of an
// employee's two-step sign-in. Now each is said under its control too: End's; Test connection's; the button that
// opened the dialog - where the focus went back. The alert line says it as before; the line under the control is no
// live region; it is brought into view once said (A56-8). A page left: the alert line alone, named, as before.
import process from "node:process";
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, pressEscape, region, session, unloadPortal,
  wait } from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const AT = "2026-12-05T08:15:00+00:00";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const EMP_SESSION = "GET /api/portal/auth/session";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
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
  "GET /api/portal/admin/overview": OVERVIEW, "GET /api/portal/admin/employees": { body: [ANN] },
  "GET /api/portal/admin/employees/u1": { body: ANN }, "GET /api/portal/admin/activity": { body: [] },
  "GET /api/portal/admin/modules": { body: [] },                     // the employee's page lists them (Assign)
  [REVIEW]: list(entry()),
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
};
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
  sign_ins: [], events: [], wrong_passwords: [],
};
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
let server, page, scrolled;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  scrolled = [];
  Element.prototype.scrollIntoView = function scrollIntoView(how) { scrolled.push({ el: this, how }); };
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  delete Element.prototype.scrollIntoView;
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const lines = () => [...document.querySelectorAll(".refusal-under")];
const lineUnder = (el) => (el.nextElementSibling && el.nextElementSibling.classList.contains("refusal-under")
  ? el.nextElementSibling.textContent : null);
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
// where a control is drawn (jsdom draws nothing): in the window when its refusal comes, the line is brought into view
// (N1829 - refusal-line-where-you-are.test.js holds the other side)
const at = (el, top, bottom) => { el.getBoundingClientRect = () => ({ top, bottom, height: bottom - top, left: 0,
                                                                         right: 0, width: 0 }); };
async function tap(label, root) {
  const b = button(label, root);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
  return b;
}
// closed by the browser itself (a second Escape, the focus outside it - FX20)
function closedAnyway(id) {
  document.activeElement.blur();
  pressEscape({ held: false });
  expect($(id).open).toBe(false);
}
const submitIn = async (id) => {
  $(id).querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
};
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...ADMIN_PAGES, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), "GET /api/portal/security": { body: LISTS },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Security");
}

describe("End refused, Test connection failed: said under the control too (A56-6)", () => {
  test("End refused (busy): under End, in the alert line too; the focus stays on End; brought into view", async () => {
    await employee({ "POST /api/portal/security/sessions/s2/end": BUSY });
    at(button("End"), 600, 640);
    const end = await tap("End");
    expect(region("oops")).toBe(BUSY_WORDS);
    expect(lineUnder(end)).toBe(BUSY_WORDS);
    expect(lines()).toHaveLength(1);
    expect(document.activeElement).toBe(end);
    expect(scrolled.map((s) => s.el)).toEqual([end.nextElementSibling]);
  });

  test("Test connection answered \"the test failed\": under its button, in the alert line too", async () => {
    await admin({ "POST /api/portal/admin/settings/test": { body: { ok: false, error: "no answer" } } });
    await tap("Settings", $("sideNav"));
    const test = await tap("Test connection");
    expect(region("oops")).toBe("Connection test failed: no answer");
    expect(lineUnder(test)).toBe("Connection test failed: no answer");
    expect(lines()).toHaveLength(1);
  });

  test("Test connection that worked: a status - no line", async () => {
    await admin({ "POST /api/portal/admin/settings/test": { body: { ok: true, employees: 12 } } });
    await tap("Settings", $("sideNav"));
    await tap("Test connection");
    expect(region("say")).toBe("Connected (12 employees).");
    expect(lines()).toEqual([]);
  });
});

// [the change, its request, how it is reached and sent - its dialog closed anyway - returning the button that opened
//  the dialog]
const DIALOGS = [
  ["Mark reviewed", "POST /api/portal/admin/activity/review/e1/reviewed", "admin", async () => {
    await tap("Activity", $("sideNav"));
    const opener = await tap("Mark reviewed");
    await submitIn("review-dlg");
    closedAnyway("review-dlg");
    return opener;
  }],
  ["Allow until", "POST /api/portal/admin/activity/review/e1/allow", "admin", async () => {
    await tap("Activity", $("sideNav"));
    const opener = await tap("Allow until");
    await submitIn("allow-dlg");
    closedAnyway("allow-dlg");
    return opener;
  }],
  ["Remove", "POST /api/portal/admin/activity/review/allowances/a1/remove", "admin", async () => {
    server.on(REVIEW, [list(entry()), list(entry({ allowances: [LISTED] }))]);
    await tap("Activity", $("sideNav"));
    await tap("Allowed");
    const opener = await tap("Remove");
    await tap("Yes, remove it", $("remove-dlg"));
    closedAnyway("remove-dlg");
    return opener;
  }],
  ["Reset two-step sign-in", "POST /api/portal/admin/employees/u1/reset-two-step", "admin", async () => {
    await tap("Employees", $("sideNav"));
    await tap("View", $("admbody"));
    const opener = await tap("Reset two-step sign-in");
    $("rc").value = "123456";
    await submitIn("reset-dlg");
    closedAnyway("reset-dlg");
    return opener;
  }],
  ["Forget", "POST /api/portal/security/devices/d1/forget", "employee", async () => {
    const opener = await tap("Forget");
    await tap("Yes, forget it", $("forget-dlg"));
    closedAnyway("forget-dlg");
    return opener;
  }],
  ["This wasn't me", "POST /api/portal/security/wasnt-me", "employee", async () => {
    const opener = await tap("This wasn't me");
    await tap("Yes, it wasn't me", $("wasnt-dlg"));
    closedAnyway("wasnt-dlg");
    return opener;
  }],
];

describe("a dialog closed before its refusal came: said under the button that opened it (A56-6, N1960)", () => {
  test.each(DIALOGS)("%s refused (busy)", async (_, key, who, send) => {
    const held = deferred();
    if (who === "admin") await admin({ [key]: () => held.promise });
    else await employee({ [key]: () => held.promise });
    const opener = await send();
    at(opener, 600, 640);
    held.resolve(BUSY);
    await wait(400);
    expect(region("oops")).toBe(BUSY_WORDS);                // as before: its own page, its own words
    expect(lineUnder(opener)).toBe(BUSY_WORDS);
    expect(lines()).toHaveLength(1);
    expect(scrolled.map((s) => s.el)).toEqual([opener.nextElementSibling]);
  });

  test("a dialog still open: the refusal is said in it - no line in the page (as before)", async () => {
    await admin({ "POST /api/portal/admin/activity/review/e1/reviewed": BUSY });
    await tap("Activity", $("sideNav"));
    await tap("Mark reviewed");
    await submitIn("review-dlg");
    expect($("review-dlg").open).toBe(true);
    expect($("review-err").textContent).toBe(BUSY_WORDS);
    expect(lines()).toEqual([]);
  });

  test("its page left before the refusal came: the alert line alone, named - nothing put into the page shown",
    async () => {
      const held = deferred();
      await admin({ "POST /api/portal/admin/activity/review/e1/reviewed": () => held.promise });
      await tap("Activity", $("sideNav"));
      await tap("Mark reviewed");
      await submitIn("review-dlg");
      closedAnyway("review-dlg");
      await tap("Overview", $("sideNav"));
      held.resolve(BUSY);
      await wait(400);
      expect(region("oops")).toBe(`Not marked as reviewed: ${BUSY_WORDS}`);
      expect(lines()).toEqual([]);
    });

  test("\"This wasn't me\", its page left while the next one is still read (the Security page still drawn): the alert "
    + "line alone, named - nothing put into the page being left", async () => {
      const held = deferred(), read = deferred();
      await employee({ "POST /api/portal/security/wasnt-me": () => held.promise });
      await tap("This wasn't me");
      await tap("Yes, it wasn't me", $("wasnt-dlg"));
      closedAnyway("wasnt-dlg");
      // the data kept no longer current (the browser's sign-in changed - N1955): My training reads before it draws
      document.cookie = "portal_csrf=csrf-other; path=/";
      server.on("GET /api/portal/me", () => read.promise);
      await tap("My training", $("sideNav"));
      expect($("view").querySelector("h1").textContent).toBe("Security");     // still drawn, being left
      held.resolve(BUSY);
      await wait(400);
      expect(region("oops")).toBe(`Not reported: ${BUSY_WORDS}`);
      expect(lines()).toEqual([]);
    });
});
