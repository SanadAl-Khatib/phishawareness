// W1's portal half (the browser check's W1; the manager's N508 - agent B's server half gives `how`): an entry of the
// two country kinds says how it came, in words of its own - a running session did not "sign in" from there, and a late
// answer's sign-in was not stopped. `how`: "sign_in" (the sign-in's own check - today's words), "session" (a running
// session's request from outside), "late" (the lookup service's answer came after the registry files had let the
// sign-in or request through); null on any other kind. The admins' Activity review and the employee's Security page
// say it alike - the emails' words, and the console's (agent C2's).
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const FR = { code: "FR", name: "France (FR)" };
const AT = "2026-11-19T08:15:00+00:00";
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
async function press(label) {
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  b.focus();
  b.click();
  await wait(200);
}
const REVIEW = [
  ["outside_country", "sign_in", "Signed in from outside the trusted countries"],
  ["outside_country", "session", "A signed-in account was used from outside the trusted countries"],
  ["outside_country", "late", "Let in by the registry files, then placed outside the trusted countries by the lookup "
    + "service"],
  ["outside_country", null, "Signed in from outside the trusted countries"],
  ["blocked_country", "sign_in", "Stopped: a sign-in from outside the trusted countries"],
  ["blocked_country", "session", "A signed-in account was refused on a network outside the trusted countries"],
  ["blocked_country", "late", "Let in by the registry files, then refused - the lookup service placed it outside the "
    + "trusted countries"],
  ["blocked_country", null, "Stopped: a sign-in from outside the trusted countries"],
  ["new_device", "session", "Signed in from a new device"],          // another kind with a how: its own words
];
const OWNER = [
  ["outside_country", "sign_in", "Signed in from outside the countries your organisation trusts"],
  ["outside_country", "session", "Your signed-in account was used from outside the countries your organisation trusts"],
  ["outside_country", "late", "Let in by the registry files, then placed outside the countries your organisation "
    + "trusts by the lookup service"],
  ["blocked_country", "sign_in", "Stopped: a sign-in from outside the countries your organisation trusts"],
  ["blocked_country", "session", "Your signed-in account was refused on a network outside the countries your "
    + "organisation trusts"],
  ["blocked_country", "late", "Let in by the registry files, then refused - the lookup service placed it outside the "
    + "countries your organisation trusts"],
  ["blocked_country", null, "Stopped: a sign-in from outside the countries your organisation trusts"],
  ["new_device", "late", "Signed in from a new device"],             // another kind with a how: its own words
];

describe("a country entry says how it came (W1, N508)", () => {
  test.each(REVIEW)("the admins' Activity review: %s / %s", async (kind, how, said) => {
    server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                            "GET /api/portal/admin/overview": OVERVIEW, "GET /api/portal/admin/activity": { body: [] },
                            "GET /api/portal/admin/activity/review": { body: { time_zone: null, entries: [{
                              id: "e1", account: "ann@example.test", kind, how, high: true, browser: "Firefox",
                              network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null, reviewed_by: null,
                              note: null, country: { files: FR, lookup: null, outside: [FR] }, allowances: [] }] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await press("Activity");
    expect($("rv-e1").querySelector("span:not(.badge)").textContent).toBe(said);
    if (kind === "blocked_country") {                               // the dialog names the entry the same way
      await press("Allow until");
      expect($("allow-p").textContent).toBe(`${said} - ann@example.test, 19 November 2026 at 08:15.`);
    }
  });

  test.each(OWNER)("the employee's Security page: %s / %s", async (kind, how, said) => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/security": { body: {
                              sessions: [], unfinished: [], devices: [], sign_ins: [], wrong_passwords: [],
                              events: [{ kind, how, browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1,
                                         country: { files: FR, lookup: null, outside: [FR] } }] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await press("Security");
    const noticed = [...$("empbody").querySelectorAll("section")].find((s) => s.querySelector("h4").textContent
      === "What was noticed");
    expect(noticed.querySelector("li b").textContent).toBe(said);
  });
});
