// FX110's portal twin (the manager's check, the last item of chat 48 for the portal page): after Mark reviewed went
// through - or a 404 said the entry is reviewed or gone meanwhile - the dialog goes and the lists are read again. When
// that re-read failed, the page showed the failure card alone (7a's RF2 rule: "nothing is said over the failure
// card"): what happened was never said, so a mark that went through read as one that failed. Now Mark reviewed ends
// as Allow until and Remove do (FX48's way, listAgain): the card replaces the list - no stale list stays -, leads with
// what happened, and its one alert says both, the focus on its heading. A re-read that works is as before.
import { NETWORK, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const REVIEW = "GET /api/portal/admin/activity/review";
const MARK = "POST /api/portal/admin/activity/review/e1/reviewed";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ENTRY = { id: "e1", account: "ann@example.test", kind: "new_device", high: false, browser: "Firefox",
                network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
                reviewed_by: null, note: null };
const list = (...entries) => ({ body: { entries, time_zone: null } });
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const GONE = "No such entry waits for your review.";
const REVIEW_GONE = "This entry no longer waits for your review.";              // FX103: a 404 with no words
const FAILED = "The activity could not be loaded";
const BUSY = "The server is busy - try again in a moment.";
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
const card = () => [text($("admbody").querySelector("h2")), ...[...$("admbody").querySelectorAll("p")].map(text)];
async function markReviewed(answer, again) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] }, [REVIEW]: [list(ENTRY), again],
                          [MARK]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  for (const label of ["Activity", "Mark reviewed"]) {
    const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === label);
    b.focus();
    b.click();
    await wait(200);
  }
  $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

describe("Mark reviewed, then the lists cannot be read again: the card says both (FX110)", () => {
  const OUTCOMES = [
    ["marked", { body: { status: "reviewed" } }, MARKED],
    ["reviewed meanwhile (404)", { status: 404, body: { detail: GONE } }, GONE],
    ["a 404 with no words", { status: 404, body: { detail: "" } }, REVIEW_GONE],
  ];
  const FAILURES = [
    ["a refusal", { status: 503, body: { detail: BUSY } }, BUSY],
    ["no answer", NETWORK, "The portal did not answer."],
    ["an answer of the wrong shape", { body: { entries: "none" } }, "The portal sent an answer this page cannot read."],
  ];
  const CASES = OUTCOMES.flatMap(([done, answer, said]) => FAILURES.map(([failed, again, why]) =>
    [done, failed, answer, said, again, why]));
  test.each(CASES)("%s, then %s: the card leads with what happened, one alert says both, no stale list",
    async (_, __, answer, said, again, why) => {
      await markReviewed(answer, again);
      expect(server.sent(MARK)).toHaveLength(1);
      expect($("review-dlg").open).toBe(false);
      expect(card()).toEqual([FAILED, said, why]);                  // was: [FAILED, why] - what happened unsaid
      expect(region("oops")).toBe(`${said} ${FAILED}: ${why}`);
      expect(region("say")).toBe("");
      expect($("rv")).toBeNull();                                    // the list read before is gone with it
      expect(document.activeElement).toBe($("admbody").querySelector("h2"));
    });

  test("the re-read works: the list again, what happened said, the focus on the list's heading - as before",
    async () => {
      await markReviewed({ body: { status: "reviewed" } }, list());
      expect(region("say")).toBe(MARKED);
      expect(region("oops")).toBe("");
      expect(document.activeElement).toBe($("rv-h"));
    });
});
