// FX78 (the re-review's O1 - N118's rule, "in words, not the server's names"): the Activity list says 7b's own two
// records in words - "sign_in_allowed" and "sign_in_allowance_removed" showed by their raw names. Each with what its
// record holds: where from, and until the end of which day (the record's day - the organisation's, as the dialog and
// the emails name it); who did it is the list's own "By".
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const row = (action, detail) => ({ at: "2026-11-19T08:15:00+00:00", subject_email: "ann@example.test",
                                   actor_email: "boss2@acme.test", action, detail });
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

test("an allowance given and one withdrawn, in words (FX78, O1)", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [
                            row("sign_in_allowed", { scope: "listed", countries: ["FR", "DE"], until: "2026-11-26",
                                                     note: true }),
                            row("sign_in_allowed", { scope: "any", countries: null, until: "2026-11-27", note: false }),
                            row("sign_in_allowance_removed", { scope: "listed", countries: ["FR"], until: "2026-11-26",
                                                               given_by: "boss@acme.test" }),
                            row("sign_in_allowed", { scope: "listed" }),             // an older record: no day
                          ] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [], time_zone: null } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Activity");
  b.focus();
  b.click();
  await wait(200);
  const rows = [...document.querySelectorAll("#admbody tbody tr")].map((tr) => [tr.children[2].textContent,
                                                                               tr.children[3].textContent]);
  expect(rows).toEqual([
    ["Allowed sign-ins from outside the trusted countries - from France (FR) and Germany (DE) until the end of "
      + "26 November 2026", "boss2@acme.test"],                                   // was: sign_in_allowed
    ["Allowed sign-ins from outside the trusted countries - from any country until the end of 27 November 2026",
     "boss2@acme.test"],
    ["Withdrew an allowance to sign in from outside the trusted countries - from France (FR) until the end of "
      + "26 November 2026", "boss2@acme.test"],                                   // was: sign_in_allowance_removed
    ["Allowed sign-ins from outside the trusted countries", "boss2@acme.test"],
  ]);
});
