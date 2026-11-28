// F1 point 10 (Phase 7b's Gate 2; the manager's N648): when the browser closes a change's dialog anyway (FX20) and the
// administrator opens another page before the answer comes, a refusal is still said - rightly - in the page shown
// now, but in words that did not name the change ("The server is busy - try again in a moment." on the Employees
// page, about a Mark reviewed on the Activity page). Now it names what was refused: "<what was refused>: <the
// refusal's own sentence>" - "Not marked as reviewed: ", "Not allowed: ", "Not removed: " and, for the reset of an
// employee's two-step sign-in, "Not reset: ". Only on that path: on the change's own page a refusal is said as
// before (in its dialog, or in the page when the dialog was closed anyway). A refusal is never dropped.
import { NETWORK, deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMPLOYEES = "GET /api/portal/admin/employees";
const DETAIL = "GET /api/portal/admin/employees/u1";
const MODULES = "GET /api/portal/admin/modules";
const POLICIES = "GET /api/portal/admin/policies";
const ACTIVITY = "GET /api/portal/admin/activity";
const REVIEW = "GET /api/portal/admin/activity/review";
const REVIEWED = "POST /api/portal/admin/activity/review/e1/reviewed";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const REMOVE = "POST /api/portal/admin/activity/review/allowances/a1/remove";
const RESET = "POST /api/portal/admin/employees/u1/reset-two-step";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const US = { code: "US", name: "United States (US)" };
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-12-04T00:00:00+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-27T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const WRONG_WORDS = "That code is not right. Type the code your authenticator app shows now.";
const WRONG = { status: 403, body: { detail: WRONG_WORDS, code: "wrong_code", tries_left: 2 } };
const NO_ANSWER_RESET = "The portal did not answer - try again with a new code: the one you typed may have been used.";
const PAGES = {
  [OVERVIEW_READ]: OVERVIEW, [EMPLOYEES]: { body: [ANN] }, [DETAIL]: { body: ANN }, [MODULES]: { body: [MODULE] },
  [POLICIES]: { body: [POLICY] }, [ACTIVITY]: { body: [] }, [REVIEW]: list(entry()),
};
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
const tabs = () => document.querySelector("#view .tabs");
const current = () => tabs().querySelector("[aria-current=page]").textContent;
const heading = () => text($("admbody").querySelector("h2"));
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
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
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...PAGES, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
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
// Each change: its page, how its request is sent and its dialog closed anyway, the words that name it.
const CHANGES = {
  "Mark reviewed": { key: REVIEWED, start: "Activity", before: [list(entry())], named: "Not marked as reviewed: ",
                     async send() { await tap("Mark reviewed"); await submitIn("review-dlg"); closedAnyway("review-dlg"); } },
  "Allow until": { key: ALLOW, start: "Activity", before: [list(entry())], named: "Not allowed: ",
                   async send() { await tap("Allow until"); await submitIn("allow-dlg"); closedAnyway("allow-dlg"); } },
  "Remove": { key: REMOVE, start: "Activity", before: [list(), list(entry({ allowances: [LISTED] }))],
              named: "Not removed: ",
              async send() {
                await tap("Allowed");
                document.querySelector("#rv-list .allowances button").click();
                await wait(200);
                await tap("Yes, remove it", $("remove-dlg"));
                closedAnyway("remove-dlg");
              } },
  "Reset two-step sign-in": { key: RESET, start: "Employees", before: null, named: "Not reset: ",
                              async send() {
                                await tap("View", $("admbody"));
                                await tap("Reset two-step sign-in");
                                $("rc").value = "123456";
                                await submitIn("reset-dlg");
                                closedAnyway("reset-dlg");
                              } },
};
async function sent(name, held) {
  const c = CHANGES[name];
  await admin({ ...(c.before ? { [REVIEW]: c.before } : {}), [c.key]: () => held.promise });
  await tap(c.start);
  await c.send();
}
const REFUSALS = [["503", BUSY, BUSY_WORDS]];

describe("its dialog closed anyway, another page chosen, then the refusal: said there, naming the change", () => {
  const CASES = Object.keys(CHANGES).flatMap((name) => REFUSALS.map(([what, answer, words]) => [name, what, answer,
                                                                                                    words]));
  test.each(CASES)("%s refused (%s)", async (name, _, answer, words) => {
    const held = deferred();
    await sent(name, held);
    const other = CHANGES[name].start === "Activity" ? "Employees" : "Policies";
    await tap(other);
    const reads = { review: server.sent(REVIEW).length, detail: server.sent(DETAIL).length };
    const focus = document.activeElement, said = heard();
    held.resolve(answer);
    await wait(400);
    expect(said()).toEqual([`oops: ${CHANGES[name].named}${words}`]);
    expect(region("oops")).toBe(`${CHANGES[name].named}${words}`);
    expect(current()).toBe(other);                                    // the page chosen stays
    expect(heading()).toBe(other);
    expect(document.activeElement).toBe(focus);                      // the focus is not taken
    expect(server.sent(REVIEW)).toHaveLength(reads.review);          // nothing read again
    expect(server.sent(DETAIL)).toHaveLength(reads.detail);
  });

  test("Reset two-step sign-in refused with no answer: its own sentence, named", async () => {
    const held = deferred();
    await sent("Reset two-step sign-in", held);
    await tap("Policies");
    const said = heard();
    held.resolve(NETWORK);
    await wait(400);
    expect(said()).toEqual([`oops: Not reset: ${NO_ANSWER_RESET}`]);
  });

  test("Reset two-step sign-in refused as a wrong code: the tries left with it, named; nothing marked", async () => {
    const held = deferred();
    await sent("Reset two-step sign-in", held);
    await tap("Policies");
    const said = heard();
    held.resolve(WRONG);
    await wait(400);
    expect(said()).toEqual([`oops: Not reset: ${WRONG_WORDS} 2 tries left.`]);
    expect(heading()).toBe("Policies");
    expect($("rc").hasAttribute("aria-invalid")).toBe(false);        // nothing marked in the closed dialog
    expect($("rc-error").textContent).toBe("");
  });
});

describe("on the change's own page: as before", () => {
  test.each(Object.keys(CHANGES))("%s refused after its dialog was closed anyway: the refusal's own words, in the page",
    async (name) => {
      const held = deferred();
      await sent(name, held);
      const said = heard();
      held.resolve(BUSY);
      await wait(400);
      expect(said()).toEqual([`oops: ${BUSY_WORDS}`]);
    });

  test("Mark reviewed refused with its dialog open: said in the dialog, not in the page", async () => {
    await admin({ [REVIEWED]: BUSY });
    await tap("Activity");
    await tap("Mark reviewed");
    await submitIn("review-dlg");
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    expect($("review-err").textContent).toBe(BUSY_WORDS);
    expect(region("oops")).toBe("");
  });
});
