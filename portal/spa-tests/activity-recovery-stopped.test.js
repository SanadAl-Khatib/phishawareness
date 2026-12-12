// FX71 (the re-review's RF1 - FX17, N434): the Activity list says FX17's record of a recovery code spent on a sign-in
// Block stopped ({left, stopped: true}) in words of its own - FX17's: "A recovery code was used up on a sign-in that
// was stopped". It read "Signed in with a recovery code - 9 left": a sign-in that never happened, the confusion F4
// named, on the administrators' page. The other recovery-code rows read as before.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const row = (detail) => ({ at: "2026-11-19T08:15:00+00:00", subject_email: "ann@example.test",
                           actor_email: "ann@example.test", action: "recovery_code_used", detail });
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

test("a recovery code used up on a sign-in Block stopped is said so - not as a sign-in (FX71, RF1)", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [row({ left: 9, stopped: true }), row({ left: 7 }),
                                                                     row({ at: "replace", left: 6 })] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [], time_zone: null } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Activity");
  b.focus();
  b.click();
  await wait(200);
  const said = [...document.querySelectorAll("#admbody tbody tr")].map((tr) => tr.children[2].textContent);
  expect(said).toEqual([
    "A recovery code was used up on a sign-in that was stopped - 9 left",     // was: Signed in with a recovery code
    "Signed in with a recovery code - 7 left",
    "Used a recovery code to begin changing the authenticator app - 6 left",
  ]);
});
