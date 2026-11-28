// FX79, the portal page's half (the re-review's O2 - the console's twin is agent C2's N589): an allowance on an entry
// whose country was unknown keeps ["unknown"] ("these countries" covers it - N212); the Allowed list and Remove's
// question said it through countryName as "Allowed from unknown until ...". Now the page names the special codes as
// the server's name_of does ("an unknown country", "a private network"), and the names table's own names only: a
// code that is a name every object has reads as itself, never an inherited value.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const entry = (countries) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1,
                                reviewed_at: "2026-11-19T08:30:00+00:00", reviewed_by: "boss2@acme.test", note: null,
                                country: null, allowances: [{ id: "a1", scope: "listed", countries,
                                                              until: "2026-11-27T00:00:00+00:00",
                                                              granted_by: "boss2@acme.test" }] });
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

test.each([
  [["unknown"], "Allowed from an unknown country until the end of 26 November 2026 - by boss2@acme.test."],
  [["FR", "unknown"], "Allowed from France (FR) and an unknown country until the end of 26 November 2026 - by "
    + "boss2@acme.test."],
  [["private"], "Allowed from a private network until the end of 26 November 2026 - by boss2@acme.test."],
  [["toString"], "Allowed from toString until the end of 26 November 2026 - by boss2@acme.test."],
])("an allowance from %j says its countries as the server names them (FX79, O2)", async (countries, said) => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          "GET /api/portal/admin/activity/review": [{ body: { entries: [], time_zone: null } },
                                                                    { body: { entries: [entry(countries)],
                                                                              time_zone: null } }] });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  for (const label of ["Activity", "Allowed"]) {
    const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === label);
    b.focus();
    b.click();
    await wait(200);
  }
  expect(document.querySelector("#rv-list .allowances li span").textContent).toBe(said);
});
