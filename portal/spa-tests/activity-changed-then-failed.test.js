// FX48 (Phase 7b's React review R4, N465): after "Allow until" or Remove went through, a failed re-read of the lists
// no longer swallows what was done. The allowance or its removal has already changed who may sign in and emailed the
// employee - but the page said only "The activity could not be loaded - ...": taken as a failure, "Allow until" again
// gave a second allowance (a second email; with All countries, a second code). Now the failure card leads with the
// change, and its one alert says the change first, then the failed read. "Mark reviewed" does the same since FX110
// (until then RF2's rule: its failure card alone said why); a list that fails with no change before it is as before.
import { NETWORK, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = (id) => `POST /api/portal/admin/activity/review/${id}/allow`;
const REMOVE = (id) => `POST /api/portal/admin/activity/review/allowances/${id}/remove`;
const REVIEWED = (id) => `POST /api/portal/admin/activity/review/${id}/reviewed`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-11-27T00:00:00+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const ALLOWED = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const REMOVED = "Removed. From the next sign-in or request it lets nothing through; the person is told.";
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const BUSY = "The server is busy - try again in a moment.";
const FAILED = "The activity could not be loaded";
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
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function activityPage(routes) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
}
const card = () => [text($("admbody").querySelector("h2")), ...[...$("admbody").querySelectorAll("p")].map(text)];
function submitAllow() {
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe("a change went through, then the lists could not be read again (FX48, R4)", () => {
  test.each([
    ["a refusal", { status: 503, body: { detail: BUSY } }, BUSY],
    // (a lost answer's own words are the list's as before - not this fix's: null here)
    ["no answer", NETWORK, null],
    ["an answer of the wrong shape", { body: { entries: "none" } }, "The portal sent an answer this page cannot read."],
  ])("Allow until, then %s: the card leads with the allowance; said first, then the failure", async (_, again, why) => {
    await activityPage({ [REVIEW]: [list(entry()), again],
                         [ALLOW("e1")]: { body: { status: "allowed", allowance: LISTED } } });
    await tap("Allow until");
    await submitAllow();
    expect(server.sent(ALLOW("e1"))).toHaveLength(1);
    const shown = card();
    expect(shown.slice(0, 2)).toEqual([FAILED, ALLOWED]);          // was: [FAILED, why] - the allowance unsaid
    expect(shown).toHaveLength(3);
    if (why) expect(shown[2]).toBe(why);
    expect(region("oops")).toBe(`${ALLOWED} ${FAILED}: ${shown[2]}`);
    expect(document.activeElement).toBe($("admbody").querySelector("h2"));
    expect(text($("admbody").querySelector("button"))).toBe("Try again");
  });

  test("Remove, then a refusal: the card leads with the removal", async () => {
    await activityPage({ [REVIEW]: [list(), list(entry({ allowances: [LISTED] })), { status: 503, body: { detail: BUSY } }],
                         [REMOVE("a1")]: { body: { status: "removed" } } });
    await tap("Allowed");
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    await tap("Yes, remove it", $("remove-dlg"));
    expect(card()).toEqual([FAILED, REMOVED, BUSY]);
    expect(region("oops")).toBe(`${REMOVED} ${FAILED}: ${BUSY}`);
  });

  test("gone meanwhile (404), then a refusal: what the 404 said leads", async () => {
    const gone = "No such entry waits for your review.";
    await activityPage({ [REVIEW]: [list(entry()), { status: 503, body: { detail: BUSY } }],
                         [ALLOW("e1")]: { status: 404, body: { detail: gone } } });
    await tap("Allow until");
    await submitAllow();
    expect(card()).toEqual([FAILED, gone, BUSY]);
    expect(region("oops")).toBe(`${gone} ${FAILED}: ${BUSY}`);
  });

  test("Mark reviewed, then a refusal: the card leads with the mark too (FX110 - was RF2's failure card alone)",
    async () => {
      await activityPage({ [REVIEW]: [list(entry({ kind: "new_device", high: false })),
                                      { status: 503, body: { detail: BUSY } }],
                           [REVIEWED("e1")]: { body: { status: "reviewed" } } });
      await tap("Mark reviewed");
      $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(200);
      expect(card()).toEqual([FAILED, MARKED, BUSY]);               // was: [FAILED, BUSY]
      expect(region("oops")).toBe(`${MARKED} ${FAILED}: ${BUSY}`);
    });

  test("the lists failing with no change before them: as before", async () => {
    await activityPage({ [REVIEW]: { status: 503, body: { detail: BUSY } } });
    expect(card()).toEqual([FAILED, BUSY]);
    expect(region("oops")).toBe(BUSY);
  });
});
