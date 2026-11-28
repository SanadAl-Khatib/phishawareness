// FX103 (agent D's own find in FX98; the manager's yes for all three dialogs): "Allow until", Remove and Mark reviewed
// take a 404 as "gone meanwhile" - the dialog goes, the list comes again and the 404's words are said. A 404 whose words
// are empty (`detail` "", only spaces, or an empty list) was said as the dialog's success: `gone || ALLOWED_SAID` gave
// "Allowed. ..." as an alert, Remove's twin "Removed. ...", Mark reviewed's twin "Marked as reviewed. ..." as a status -
// each for something that did not happen (or a blank alert, for spaces). Now each says a fixed sentence of its own, as
// an alert as a 404's words are, which claims nothing that did not happen. A 404 with words says them, as before.
import { loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const REMOVE = "POST /api/portal/admin/activity/review/allowances/a1/remove";
const MARK = "POST /api/portal/admin/activity/review/e1/reviewed";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-11-26T22:59:59+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
// the page's own sentences (new) - and the successes they replace
const ALLOW_GONE = "This entry is no longer there to allow.";
const REMOVE_GONE = "This allowance is no longer active.";
const REVIEW_GONE = "This entry no longer waits for your review.";
const SUCCESSES = ["Allowed.", "Removed.", "Marked as reviewed."];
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
const submit = async (id) => {
  $(id).querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
};
// each dialog, pressed through to its request, answered `answer`; its dialog's id
const DIALOGS = {
  "Allow until": async (answer) => {
    await activityPage({ [REVIEW]: list(entry()), [ALLOW]: answer });
    await tap("Allow until");
    await submit("allow-dlg");
    return ["allow-dlg", ALLOW];
  },
  Remove: async (answer) => {
    await activityPage({ [REVIEW]: [list(), list(entry({ allowances: [LISTED] }))], [REMOVE]: answer });
    await tap("Allowed");
    const remove = document.querySelector("#rv-list .allowances button");      // the allowance's Remove
    remove.focus();
    remove.click();
    await wait(200);
    await tap("Yes, remove it", $("remove-dlg"));
    return ["remove-dlg", REMOVE];
  },
  "Mark reviewed": async (answer) => {
    await activityPage({ [REVIEW]: list(entry()), [MARK]: answer });
    await tap("Mark reviewed");
    await submit("review-dlg");
    return ["review-dlg", MARK];
  },
};
const OWN = { "Allow until": ALLOW_GONE, Remove: REMOVE_GONE, "Mark reviewed": REVIEW_GONE };
// every live region of the page that holds the words now
const holding = (words) => [...document.querySelectorAll('[role="alert"], [role="status"], [aria-live]')]
  .filter((r) => r.textContent.includes(words)).map((r) => r.id);

describe("a 404 with no words says the page's own sentence, never the dialog's success (FX103)", () => {
  test.each([
    ["Allow until", ""], ["Allow until", "   "], ["Allow until", []],
    ["Remove", ""], ["Remove", "   "], ["Remove", []],
    ["Mark reviewed", ""], ["Mark reviewed", "   "], ["Mark reviewed", []],
  ])("%s, a 404 whose detail is %j: the dialog goes, the list again, its own sentence as an alert",
    async (which, detail) => {
      const [dialog, sent] = await DIALOGS[which]({ status: 404, body: { detail } });
      expect(server.sent(sent)).toHaveLength(1);
      expect($(dialog).open).toBe(false);
      expect(document.activeElement).toBe($("rv-h"));
      expect(region("oops")).toBe(OWN[which]);                       // was: the success, or a blank alert
      expect(region("say")).toBe("");
      for (const success of SUCCESSES) expect(holding(success)).toEqual([]);
    });

  test.each(Object.keys(DIALOGS))("%s, a 404 with words: they are said, as before", async (which) => {
    await DIALOGS[which]({ status: 404, body: { detail: "No such entry waits for your review." } });
    expect(region("oops")).toBe("No such entry waits for your review.");
  });
});
