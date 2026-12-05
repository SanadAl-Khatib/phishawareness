// Phase 8, the portal plan's item 16 (g) - the user's I1 list: "Allow until" answered with a yes the page cannot read
// (ALLOW_UNREAD) said NOTHING when its page was left - its dialog closed anyway (FX20), another page chosen before the
// answer came (FX132's N844 dropped every answer there). The person was never told an allowance may have been given.
// Now what happened is said on the page shown, never dropped - and nothing is read, drawn or focused there: a yes of
// Mark reviewed, Allow until, Remove or the reset of an employee's two-step sign-in in the toast (its own words);
// an answer the page cannot read in the alert line; a 404 (gone meanwhile) in the alert line, named as a refusal is
// ("Not marked as reviewed: ", "Not allowed: ", "Not removed: " - F1 point 10's words). A refusal: as before.
import { deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const DETAIL = "GET /api/portal/admin/employees/u1";
const REVIEW = "GET /api/portal/admin/activity/review";
const REVIEWED = "POST /api/portal/admin/activity/review/e1/reviewed";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const REMOVE = "POST /api/portal/admin/activity/review/allowances/a1/remove";
const RESET = "POST /api/portal/admin/employees/u1/reset-two-step";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const US = { code: "US", name: "United States (US)" };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-12-04T00:00:00+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-27T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, [DETAIL]: { body: ANN },
  "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/policies": { body: [] },
  "GET /api/portal/admin/activity": { body: [] }, [REVIEW]: list(entry()),
};
const MARKED = "Marked as reviewed. It is on the Reviewed list now.";
const ALLOWED = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const REMOVED = "Removed. From the next sign-in or request it lets nothing through; the person is told.";
const UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was given. "
  + "Look at the Allowed list to see it.";
const RESET_WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
  + "again at their next sign-in.";
const GONE = (detail) => ({ status: 404, body: { detail } });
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
const current = () => $("sideNav").querySelector("[aria-current=page]").textContent;
const heading = () => text($("admbody").querySelector("h1"));
async function tap(label, root = $("view")) {
  const b = buttonsIn(root).find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// every text the status line, the alert line and the toast take from now on
function heard() {
  const took = [];
  for (const id of ["say", "oops", "toast"]) {
    const box = $(id);
    new MutationObserver(() => took.push(`${id}: ${box.textContent}`))
      .observe(box, { childList: true, characterData: true, subtree: true });
  }
  return () => took.filter((t) => !t.endsWith(": "));
}
// closed by the browser itself (a second Escape, the focus outside it - FX20)
function closedAnyway(id) {
  document.activeElement.blur();
  pressEscape({ held: false });
  expect($(id).open).toBe(false);
}
const submitIn = async (id) => {
  $(id).querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
};
const CHANGES = {
  "Mark reviewed": { key: REVIEWED, start: "Activity", before: [list(entry())],
                     async send() { await tap("Mark reviewed"); await submitIn("review-dlg"); closedAnyway("review-dlg"); } },
  "Allow until": { key: ALLOW, start: "Activity", before: [list(entry())],
                   async send() { await tap("Allow until"); await submitIn("allow-dlg"); closedAnyway("allow-dlg"); } },
  "Remove": { key: REMOVE, start: "Activity", before: [list(), list(entry({ allowances: [LISTED] }))],
              async send() {
                await tap("Allowed");
                document.querySelector("#rv-list .allowances button").click();
                await wait(200);
                await tap("Yes, remove it", $("remove-dlg"));
                closedAnyway("remove-dlg");
              } },
  "Reset two-step sign-in": { key: RESET, start: "Employees", before: null,
                              async send() {
                                await tap("View", $("admbody"));
                                await tap("Reset two-step sign-in");
                                $("rc").value = "123456";
                                await submitIn("reset-dlg");
                                closedAnyway("reset-dlg");
                              } },
};
// the change sent, its dialog closed anyway, another page chosen - then `answer`
async function answeredOnAnotherPage(name, answer) {
  const c = CHANGES[name];
  const held = deferred();
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...PAGES, ...(c.before ? { [REVIEW]: c.before } : {}),
                          [c.key]: () => held.promise });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap(c.start);
  await c.send();
  const other = c.start === "Activity" ? "Employees" : "Policies";
  await tap(other);
  const reads = { review: server.sent(REVIEW).length, detail: server.sent(DETAIL).length };
  const focus = document.activeElement, said = heard();
  held.resolve(answer);
  await wait(400);
  expect(current()).toBe(other);                                      // the page chosen stays
  expect(heading()).toBe(other);
  expect(document.activeElement).toBe(focus);                        // the focus is not taken
  expect(server.sent(REVIEW)).toHaveLength(reads.review);            // nothing read again
  expect(server.sent(DETAIL)).toHaveLength(reads.detail);
  return said;
}

// (it was 8 s; since N1512 every toast stays until it is dismissed - toasts-stay.test.js)
describe("a yes: its own words in the toast, until it is dismissed", () => {
  test.each([
    ["Mark reviewed", { body: { status: "reviewed" } }, MARKED],
    ["Allow until", { body: { status: "allowed" } }, ALLOWED],
    ["Remove", { body: { status: "removed" } }, REMOVED],
    ["Reset two-step sign-in", { body: { status: "reset", sessions_ended: 1 } }, RESET_WORDS],
  ])("%s", async (name, answer, words) => {
    const said = await answeredOnAnotherPage(name, answer);
    // the sign-in's first toast: heard with how to reach its Dismiss (A56-2, N1959); shown with its words alone
    expect(said()).toEqual([`toast: ${withF8(words)}`]);
    await wait(10_000);
    expect($("toast").textContent).toBe(withF8(words));
    expect([...$("toasts").querySelectorAll(".toast > span")].map((s) => s.textContent)).toEqual([words]);
  });
});

describe("an answer the page cannot read, a 404: in the alert line", () => {
  test("Allow until answered with a yes the page cannot read: ALLOW_UNREAD - it may have been given", async () => {
    const said = await answeredOnAnotherPage("Allow until", { body: { status: "something else" } });
    expect(said()).toEqual([`oops: ${UNREAD}`]);
  });

  test.each([
    ["Mark reviewed", "Not marked as reviewed: ", "Someone else marked it."],
    ["Allow until", "Not allowed: ", "That entry is gone."],
    ["Remove", "Not removed: ", "That allowance has ended."],
  ])("%s answered 404: its words, named", async (name, named, words) => {
    const said = await answeredOnAnotherPage(name, GONE(words));
    expect(said()).toEqual([`oops: ${named}${words}`]);
    expect(region("oops")).toBe(`${named}${words}`);
  });
});

describe("its page left while the lists are read again, after the answer came", () => {
  test("Allow until's unreadable yes: ALLOW_UNREAD in the alert line - nothing drawn or focused", async () => {
    const reread = deferred();
    server = portalServer({ [ADM_SESSION]: session(ADMIN), ...PAGES,
                            [REVIEW]: [list(entry()), () => reread.promise],
                            [ALLOW]: { body: { status: "something else" } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await tap("Activity");
    await tap("Allow until");
    await submitIn("allow-dlg");                                         // answered: the lists asked again, held
    await tap("Employees");
    const focus = document.activeElement, said = heard();
    reread.resolve(list(entry()));
    await wait(400);
    expect(said()).toEqual([`oops: ${UNREAD}`]);
    expect([current(), heading(), document.activeElement]).toEqual(["Employees", "Employees", focus]);
  });
});

describe("on its own page, the lists read again and refused: the failure card says what happened - nothing more", () => {
  test("Mark reviewed: the card leads with it, one alert; no toast", async () => {
    server = portalServer({ [ADM_SESSION]: session(ADMIN), ...PAGES,
                            [REVIEW]: [list(entry()), { status: 503, body: { detail: "The server is busy - try again in a moment." } }],
                            [REVIEWED]: { body: { status: "reviewed" } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await tap("Activity");
    await tap("Mark reviewed");
    const said = heard();
    await submitIn("review-dlg");
    await wait(400);
    expect(said().filter((t) => t.startsWith("toast:"))).toEqual([]);
    expect(region("oops").split(MARKED)).toHaveLength(2);                 // said once, leading the failure
  });
});
