// FX86 (agent D's own find in FX48): the Activity page says a lost answer in the page's own words - "The portal did
// not answer." - as its other reads do (the Security page, the two-step page, the Settings card). It said the
// browser's own words for a fetch that failed ("Failed to fetch" in Chrome; others differ), in English or not.
import { NETWORK, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const NO_ANSWER = "The portal did not answer.";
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

test("a lost answer of the Activity page is said in the page's own words (FX86)", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": NETWORK,
                          "GET /api/portal/admin/activity/review": { body: { entries: [], time_zone: null } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Activity");
  b.focus();
  b.click();
  await wait(200);
  expect(document.querySelector("#admbody h2").textContent).toBe("The activity could not be loaded");
  expect(document.querySelector("#admbody p").textContent).toBe(NO_ANSWER);        // was: Failed to fetch
  expect(region("oops")).toBe(NO_ANSWER);
});
