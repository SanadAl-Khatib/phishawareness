// Times and dates in the portal's own language (review C4, WCAG 3.1.2): the
// page is lang=en, so a time in the browser's locale (here a browser whose
// default is Arabic) would be read in the wrong language - every time and
// date is written in English (en-GB, as the portal's spelling is).
import {
  MIN, dialog, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const AT = "2026-10-09T14:05:00Z";
const ARABIC_DIGITS = /[٠-٩]/;
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  // a browser whose own locale is Arabic: a time asked for without a locale
  // comes in Arabic (restoreMocks undoes it after each test)
  for (const name of ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"]) {
    const own = Date.prototype[name];
    vi.spyOn(Date.prototype, name).mockImplementation(function inArabic(locales, options) {
      const none = locales === undefined || (Array.isArray(locales) && locales.length === 0);
      return own.call(this, none ? "ar-EG" : locales, options);
    });
  }
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

async function start(kind, routes) {
  server = portalServer(routes);
  page = loadPortal();
  page.App.boot();
  page.App.enter(kind);
  await wait(200);
}
const text = () => document.body.textContent;

test("the stand-in browser really writes Arabic digits by default", () => {
  server = portalServer({});
  expect(new Date(T0).toLocaleTimeString()).toMatch(ARABIC_DIGITS);
});

test("the header and Still there? say their times in English", async () => {
  await start("employee", { ...employeePages(), "GET /api/portal/auth/session": session({ idleMin: 3 }) });
  expect(document.getElementById("until").textContent).toMatch(/17:00/);
  await wait(MIN + 1000);
  expect(dialog().open).toBe(true);
  expect(document.getElementById("still-p").textContent).toMatch(/09:03/);
  expect(text()).not.toMatch(ARABIC_DIGITS);
});

test("where a newer sign-in came from - in English", async () => {
  await start("employee", {
    "GET /api/portal/auth/session": signedOut("signed_in_elsewhere", "You were signed out.",
      { at: "2026-10-10T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" }),
    "POST /api/portal/auth/logout": { status: 204 } });
  expect(text()).toContain("That sign-in was at 10 October 2026 at 08:59 from Edge on Windows");
  expect(text()).not.toMatch(ARABIC_DIGITS);
});

test("an employee's acknowledged policies and history - in English", async () => {
  await start("employee", {
    ...employeePages(),
    "GET /api/portal/policies": { body: [{ id: "p1", title: "Acceptable use", version: "1",
                                           acknowledged: true, acknowledged_at: AT, body_html: "" }] },
    "GET /api/portal/auth/session": session(),
    "GET /api/portal/history": { body: [{ module: "Phishing 101", score: 0.9, passed: true,
                                          attempted_at: AT }] } });
  document.querySelector('[data-act="Emp.tab"][data-args=\'["policies"]\']').click();
  await wait(0);
  expect(text()).toContain("Acknowledged 9 October 2026 at 14:05");
  document.querySelector('[data-act="Emp.tab"][data-args=\'["history"]\']').click();
  await wait(200);
  expect(text()).toContain("9 October 2026 at 14:05");
  expect(text()).not.toMatch(ARABIC_DIGITS);
});

test("the admin overview and the ticket log - in English", async () => {
  const boss = { id: "pa-1", email: "boss@acme.test", role: "super_admin", tenant_id: null };
  const ticket = { event: "escalation", user_email: "ann@acme.test", ok: true, created_at: AT };
  await start("admin", {
    "GET /api/portal/admin/auth/session": session(boss),
    "GET /api/portal/admin/overview": { body: {
      by_status: {}, employees: 1, modules: 0, pending_escalations: [], last_sync_at: AT,
      flagged: [{ full_name: "Ann", email: "ann@acme.test", band: "High", elevated_since: AT }],
      recent_tickets: [ticket] } },
    "GET /api/portal/admin/ticket-config": { body: { enabled: false } },
    "GET /api/portal/admin/tickets": { body: [ticket] } });
  expect(text()).toContain("Last sync: 9 October 2026 at 14:05");
  expect(text()).toContain("9 Oct 2026");                     // the flagged person's date
  expect(text()).not.toMatch(ARABIC_DIGITS);
  document.querySelector('[data-act="Adm.home"][data-args=\'["ticketing"]\']').click();
  await wait(200);
  expect(document.querySelector("#admbody").textContent).toContain("9 October 2026 at 14:05");
  expect(text()).not.toMatch(ARABIC_DIGITS);
});
