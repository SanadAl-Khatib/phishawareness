// Phase 8, the fix round of the re-review: the code review's C-1 with the accessibility review's A-3 - item 16 (g)'s
// "never dropped" had two paths left. (a) The reset of an employee's two-step sign-in went through on its own page, and
// while that page was read again the administrator chose another page ("All employees", the rail): the read came back
// for a page left, and "Two-step sign-in was reset for ..." was said nowhere. (b) Mark reviewed, Allow until or Remove
// went through and the review lists were read again - and another list ("Reviewed", "Allowed") was asked meanwhile:
// that read overtook the re-read, which then dropped the change's words - Allow until's "cannot tell whether the
// allowance was given" with them, the one answer the person must act on. Now (a) is said in the toast, as for any page
// left (N1605); (b) is said as on the page - the list asked for draws, the focus stays on its button.
import process from "node:process";
import { buttonsIn, deferred, loadPortal, portalServer, region, session, unloadPortal, wait, withF8 } from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const DETAIL = "GET /api/portal/admin/employees/u1";
const REVIEW = "GET /api/portal/admin/activity/review";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const US = { code: "US", name: "United States (US)" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-27T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] },
  "GET /api/portal/admin/modules": { body: [] }, "GET /api/portal/admin/policies": { body: [] },
  "GET /api/portal/admin/activity": { body: [] },
};
const RESET_WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
  + "again at their next sign-in.";
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was given. "
  + "Look at the Allowed list to see it.";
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
const heading = () => text($("admbody").querySelector("h1"));
const toasts = () => [...$("toasts").querySelectorAll(".toast > span")].map((s) => s.textContent);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label, root = $("view")) => press(buttonsIn(root).find((b) => text(b) === label));
const submitIn = async (id) => {
  $(id).querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
};
async function admin(routes) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...PAGES, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}

describe("(a) the reset went through; its page left while it is read again: said in the toast (A-3)", () => {
  test.each([
    ["All employees", () => press(buttonsIn($("view")).find((b) => text(b).endsWith("All employees"))), "Employees"],
    ["a page in the rail", () => tap("Policies"), "Policies"],
  ])("%s chosen meanwhile", async (_, leave, shown) => {
    const again = deferred();
    await admin({ [DETAIL]: [{ body: ANN }, () => again.promise],
                  "POST /api/portal/admin/employees/u1/reset-two-step": { body: { status: "reset" } } });
    await tap("Employees");
    await tap("View");
    await tap("Reset two-step sign-in");
    $("rc").value = "123456";
    await submitIn("reset-dlg");                                     // it went through: the page is read again
    expect(server.sent(DETAIL)).toHaveLength(2);
    await leave();
    const focus = document.activeElement;
    again.resolve({ body: { ...ANN, two_step: false } });
    await wait(200);
    expect(heading()).toBe(shown);                                   // the page chosen stays, nothing drawn over it
    expect(toasts()).toEqual([RESET_WORDS]);
    expect(region("toast")).toBe(withF8(RESET_WORDS));               // the tab's first toast heard (A56-2, N1959)
    expect([region("say"), region("oops")]).toEqual(["", ""]);
    expect(document.activeElement).toBe(focus);
  });
});

describe("(b) a change on the Activity page; another review list asked while the lists are read again: said there",
  () => {
    test("Allow until answered with a yes the page cannot read, Reviewed asked meanwhile: the alert line says it",
      async () => {
        const again = deferred();
        await admin({ [REVIEW]: [list(entry()), () => again.promise, list()],
                      "POST /api/portal/admin/activity/review/e1/allow": { body: { status: "something else" } } });
        await tap("Activity");
        await tap("Allow until");
        await submitIn("allow-dlg");                                 // answered: the lists are read again
        await tap("Reviewed");                                       // that read overtakes them: Reviewed drawn
        const focus = document.activeElement;
        expect(text(focus)).toBe("Reviewed");
        again.resolve(list(entry()));
        await wait(200);
        expect(region("oops")).toBe(UNREAD);                         // was: said nowhere
        expect(document.activeElement).toBe(focus);                  // the focus stays on the list asked for
        expect(server.sent(REVIEW).map((r) => r.query.get("state"))).toEqual(["open", "open", "reviewed"]);
      });

    test("Mark reviewed, Allowed asked meanwhile: its yes in the status line", async () => {
      const again = deferred();
      await admin({ [REVIEW]: [list(entry()), () => again.promise, list()],
                    "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "reviewed" } } });
      await tap("Activity");
      await tap("Mark reviewed");
      await submitIn("review-dlg");
      await tap("Allowed");
      again.resolve(list());
      await wait(200);
      expect([region("say"), region("oops")]).toEqual([MARKED, ""]);
      expect(toasts()).toEqual([]);
    });

    test("the overtaken re-read refused: no card of its own over the list asked for - the words still said",
      async () => {
        const again = deferred();
        await admin({ [REVIEW]: [list(entry()), () => again.promise, list()],
                      "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "reviewed" } } });
        await tap("Activity");
        await tap("Mark reviewed");
        await submitIn("review-dlg");
        await tap("Allowed");
        again.resolve({ status: 503, body: { detail: "Busy." } });
        await wait(200);
        expect(heading()).not.toBe("The activity could not be loaded");
        expect([region("say"), region("oops")]).toEqual([MARKED, ""]);
      });

    test("the re-read not overtaken, its own failure card up: it says the words itself, once (as before)", async () => {
      await admin({ [REVIEW]: [list(entry()), { status: 503, body: { detail: "Busy." } }],
                    "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "reviewed" } } });
      await tap("Activity");
      await tap("Mark reviewed");
      await submitIn("review-dlg");
      expect(heading()).toBe("The activity could not be loaded");
      expect(region("oops")).toBe(`${MARKED} The activity could not be loaded: Busy.`);
      expect(region("say")).toBe("");
    });
  });
