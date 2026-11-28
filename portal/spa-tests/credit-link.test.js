// FX37 (Phase 7b's a11y review A2, N454 - WCAG 1.4.1): IPinfo's credit link is underlined, as the console's. The
// page underlines its links on hover only (`a{text-decoration:none}`), so "IPinfo" in its muted sentence differed by
// hue alone (1.2:1) - without colour vision it did not read as a link, though the licence requires the link (N210).
// Wherever the credit line shows: the Activity review, the Settings card, the employee's Security page.
import { PALETTES, cascade, colour, ratio } from "./cascade.js";
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const AT = "2026-11-19T08:15:00+00:00";
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const PLACED = { files: US, lookup: CA, outside: [US, CA] };    // the lookup service's answer differs: credited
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
async function tap(label) {
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function admin(routes) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// The credit line's link: "IPinfo", to its site - underlined, and in the link colour, readable on the card.
function expectUnderlined(root) {
  const credit = root.querySelectorAll(".credit");
  expect(credit).toHaveLength(1);
  const link = credit[0].querySelector("a");
  expect([link.textContent, link.getAttribute("href")]).toEqual(["IPinfo", "https://ipinfo.io"]);
  expect(cascade(link, "text-decoration")).toBe("underline");           // was: none (the page's links)
  for (const palette of Object.values(PALETTES)) {                   // both palettes (Phase 8, item 2)
    expect(ratio(colour(cascade(link, "color"), palette), colour("var(--card)", palette))).toBeGreaterThanOrEqual(4.5);
  }
}

describe("IPinfo's credit link is underlined wherever it shows (FX37, A2)", () => {
  test("on the Activity review", async () => {
    await admin({ "GET /api/portal/admin/activity": { body: [] },
                  "GET /api/portal/admin/activity/review": { body: { entries: [{
                    id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
                    network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null, reviewed_by: null, note: null,
                    country: PLACED, allowances: [] }], time_zone: null } } });
    await tap("Activity");
    expectUnderlined($("rv"));
  });

  test("on the Settings card", async () => {
    await admin({
      "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "t1",
                                                  pa_service_token_set: true, onboarding_floor: 25,
                                                  inperson_after_days: 14 } },
      "GET /api/portal/admin/sign-in-countries": { body: {
        mode: "block", countries: [US], time_zone: "Europe/Paris", second_source: true,
        read_at: "2026-11-19T08:55:00+00:00", gone_since: null, install_off: false, install_switch_unknown: false,
        lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                  credit_url: "https://ipinfo.io", service: true },
        your_address: { country: "US", name: "United States (US)", second: null, second_name: null } } } });
    await tap("Settings");
    expectUnderlined($("sic"));
  });

  test("on the employee's Security page", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/security": { body: {
                              sessions: [], unfinished: [], devices: [], sign_ins: [], wrong_passwords: [],
                              events: [{ kind: "outside_country", browser: "Firefox", network: "203.0.113.0/24",
                                         at: AT, count: 1, country: PLACED }] } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
    expectUnderlined($("empbody"));
  });
});
