// FX132 (the final review's O-1; the manager's N642): an administrator page's late answer never draws over another
// page. The pages draw into #admbody: home() drew the chosen page into a new #admbody and moved no counter, and each
// page drew its answer into whatever #admbody was there - so a page still loading when another was chosen drew over
// it (its lists, its failure card, its toast); the lists read again after Mark reviewed, Allow until or Remove drew
// the Activity page under the next page's tab (still marked current), said the change and took the focus to "To
// review" (listAgain); an action pressed on a page (Sync, Assign, Publish, Retire, Save ...) drew its page again over
// the one chosen meanwhile. Now home() moves one counter, and every draw takes its answer only while the page that
// asked is still the one shown - a page's own read from its start, an action's from when it was pressed: a late
// answer draws, says and focuses nothing (an action's own toast stays: it says what was done).
import { deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";
// (each change's toast below is the sign-in's first: heard with how to reach its Dismiss - A56-2, N1959)

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMPLOYEES = "GET /api/portal/admin/employees";
const DETAIL = "GET /api/portal/admin/employees/u1";
const MODULES = "GET /api/portal/admin/modules";
const POLICIES = "GET /api/portal/admin/policies";
const TICKET_CONFIG = "GET /api/portal/admin/ticket-config";
const SETTINGS = "GET /api/portal/admin/settings";
const SIC = "GET /api/portal/admin/sign-in-countries";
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
const LISTED = { id: "a1", scope: "listed", countries: ["US"], until: "2026-11-27T00:00:00+00:00",
                 granted_by: "boss2@acme.test" };
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const list = (...entries) => ({ body: { entries, time_zone: null } });
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
// every page's reads, answered at once unless a test holds one
const PAGES = {
  [OVERVIEW_READ]: OVERVIEW,
  [EMPLOYEES]: { body: [ANN] },
  [DETAIL]: { body: ANN },
  [MODULES]: { body: [MODULE] },
  [POLICIES]: { body: [POLICY] },
  [TICKET_CONFIG]: { body: { enabled: false, webhook_url: "", auth_header_name: "", auth_header_set: false,
                             system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  [SETTINGS]: { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1", pa_service_token_set: true,
                        onboarding_floor: 30, inperson_after_days: 14 } },
  [SIC]: { body: { mode: "off", countries: [] } },
  [ACTIVITY]: { body: [] },
  [REVIEW]: list(entry()),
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
const tabs = () => document.getElementById("sideNav");
const current = () => tabs().querySelector("[aria-current=page]").textContent;
const heading = () => text($("admbody").querySelector("h1"));
const button = (label, root = $("view")) => buttonsIn(root)
  .find((x) => x.textContent.trim() === label);
async function tap(label, root) {
  const b = button(label, root);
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
// The page chosen meanwhile is shown and stays so once the late answer is in: its tab marked, its heading, the
// focus where its own choice put it (its tab), and nothing said, alerted or toasted.
async function lateAnswer(held, answer, label, title) {
  expect(current()).toBe(label);
  expect(heading()).toBe(title);
  const focus = document.activeElement, said = heard();
  held.resolve(answer);
  await wait(400);
  expect(current()).toBe(label);
  expect(heading()).toBe(title);
  expect(document.activeElement).toBe(focus);
  expect(said()).toEqual([]);
}

describe("a page still loading when another is chosen draws nothing over it (FX132)", () => {
  // [the page, how it is opened, the read held, the page chosen meanwhile, its heading]
  const LOADS = [
    ["Overview", () => tap("Overview"), OVERVIEW_READ, "Employees", "Employees"],
    ["Employees", () => tap("Employees"), EMPLOYEES, "Policies", "Policies"],
    ["an employee's page", async () => { await tap("Employees"); await tap("View", $("admbody")); }, DETAIL,
     "Policies", "Policies"],
    ["Policies", () => tap("Policies"), POLICIES, "Employees", "Employees"],
    ["Modules", () => tap("Modules"), MODULES, "Employees", "Employees"],
    ["Ticketing", () => tap("Ticketing"), TICKET_CONFIG, "Employees", "Employees"],
    ["Settings", () => tap("Settings"), SETTINGS, "Employees", "Employees"],
    ["Activity", () => tap("Activity"), REVIEW, "Employees", "Employees"],
  ];
  const CASES = LOADS.flatMap(([name, open, key, other, title]) => [
    [name, "its answer", open, key, PAGES[key], other, title],
    [name, "its refusal", open, key, BUSY, other, title],
  ]);
  test.each(CASES)("%s, then another page, then %s: nothing of it is drawn, said or focused",
    async (_, __, open, key, answer, other, title) => {
      const held = deferred();
      // the overview is read once at the sign-in: the read held is the next one
      await admin({ [key]: key === OVERVIEW_READ ? [OVERVIEW, () => held.promise] : () => held.promise });
      await open();
      await tap(other);
      await lateAnswer(held, answer, other, title);
    });

  test("Settings left and chosen again: the first one's sign-in countries are not drawn into the second's card",
    async () => {
      const held = deferred();
      await admin({ [SIC]: [() => held.promise, PAGES[SIC]] });
      await tap("Settings");
      await tap("Employees");
      await tap("Settings");
      expect(text($("sic-body"))).toContain("Off - no sign-in to the portal is checked by country.");
      held.resolve({ body: { mode: "block", countries: [US] } });
      await wait(400);
      expect(text($("sic-body"))).toContain("Off - no sign-in to the portal is checked by country.");
      expect(text($("sic-body"))).not.toContain("Block");
    });

  test("... and the first one's failed read is not said in the second's card", async () => {
    const held = deferred();
    await admin({ [SIC]: [() => held.promise, PAGES[SIC]] });
    await tap("Settings");
    await tap("Employees");
    await tap("Settings");
    const said = heard();
    held.resolve(BUSY);
    await wait(400);
    expect(text($("sic-body"))).toContain("Off - no sign-in to the portal is checked by country.");
    expect(said()).toEqual([]);
  });
});

describe("the lists read again after a change, another page chosen meanwhile (FX132 - the final review's O-1)", () => {
  async function markReviewed() {
    await tap("Mark reviewed");
    $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
  }
  async function allowUntil() {
    await tap("Allow until");
    $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
  }
  async function remove() {
    await tap("Allowed");
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    await tap("Yes, remove it", $("remove-dlg"));
  }
  // [the change, its request and answer, the lists before it, the change itself]
  // ... and the words each says (item 16 (g): what the change did is said there, never dropped)
  const CHANGES = [
    ["Mark reviewed", REVIEWED, { body: { status: "reviewed" } }, [list(entry())], markReviewed,
     "Marked as reviewed. It is on the Reviewed list now."],
    ["Allow until", ALLOW, { body: { status: "allowed", allowance: LISTED } }, [list(entry())], allowUntil,
     "Allowed. While it lasts, the entry is on the Allowed list - with Remove."],
    ["Remove", REMOVE, { body: { status: "removed" } }, [list(), list(entry({ allowances: [LISTED] }))], remove,
     "Removed. From the next sign-in or request it lets nothing through; the person is told."],
  ];
  const CASES = CHANGES.flatMap(([name, ...c]) => [[name, "answers", ...c, list()], [name, "is refused", ...c, BUSY]]);
  test.each(CASES)("%s, then Employees while the lists are read again, then the read %s: nothing drawn or focused "
    + "- what was done said in the toast", async (_, __, key, answer, before, change, words, again) => {
    const held = deferred();
    await admin({ [REVIEW]: [...before, () => held.promise], [key]: answer, [EMPLOYEES]: { body: [] } });
    await tap("Activity");
    await change();
    expect(server.sent(key)).toHaveLength(1);                       // it went through; the lists asked again
    await tap("Employees");
    const focus = document.activeElement, said = heard();
    held.resolve(again);
    await wait(400);
    expect([current(), heading(), document.activeElement]).toEqual(["Employees", "Employees", focus]);
    expect(said()).toEqual([`toast: ${withF8(words)}`]);
    expect($("rv")).toBeNull();
  });
});

describe("an action whose page was left while it was on its way does not draw that page again (FX132)", () => {
  const fill = (values) => { for (const [id, value] of Object.entries(values)) $(id).value = value; };
  // [the action, its page, how it is pressed, its request, its answer, the read its page would ask again]
  const ACTIONS = [
    ["Sync", "Overview", () => tap("↻ Run sync & escalation now"), "POST /api/portal/admin/sync",
     { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } }, OVERVIEW_READ],
    ["Assign", "Employees", async () => { await tap("View", $("admbody")); await tap("Assign"); },
     "POST /api/portal/admin/employees/u1/assign", { body: { status: "assigned" } }, DETAIL],
    ["Publish policy", "Policies", () => { fill({ pcTitle: "Clean desk" }); return tap("Publish policy"); },
     "POST /api/portal/admin/policies", { body: { assigned_remediation_to: 0 } }, POLICIES],
    ["Upload & publish", "Policies", () => {
      fill({ puTitle: "Data handling" });
      Object.defineProperty($("puFile"), "files", { value: [new File(["%PDF-1.4"], "policy.pdf")] });
      return tap("Upload & publish");
    }, "POST /api/portal/admin/policies/upload", { body: { assigned_remediation_to: 0 } }, POLICIES],
    ["Retire (a policy)", "Policies", () => tap("Retire"), "DELETE /api/portal/admin/policies/p1",
     { body: {} }, POLICIES],
    ["Create module", "Modules", () => { fill({ mKey: "remediation-desk", mTitle: "Clean desk" });
                                         return tap("Create module"); },
     "POST /api/portal/admin/modules", { body: {} }, MODULES],
    ["Retire (a module)", "Modules", () => tap("Retire"), "DELETE /api/portal/admin/modules/m1", { body: {} },
     MODULES],
    ["Save (ticketing)", "Ticketing", () => tap("Save"), "PUT /api/portal/admin/ticket-config", { body: {} },
     TICKET_CONFIG],
    ["Send test ticket", "Ticketing", () => tap("Send test ticket"), "POST /api/portal/admin/ticket-config/test",
     { body: { ok: true } }, TICKET_CONFIG],
    ["Save policy (settings)", "Settings", () => tap("Save policy"), "PUT /api/portal/admin/settings", { body: {} },
     SETTINGS],
  ];
  test.each(ACTIONS)("%s on %s, then another page while it is on its way: its page is not drawn again",
    async (_, label, act, key, answer, read) => {
      const held = deferred();
      await admin({ [key]: () => held.promise });
      await tap(label);
      await act();
      expect(server.sent(key)).toHaveLength(1);
      const other = label === "Policies" ? "Modules" : "Policies";
      await tap(other);
      const asked = server.sent(read).length, title = heading();
      held.resolve(answer);
      await wait(400);
      expect(current()).toBe(other);
      expect(heading()).toBe(title);
      expect(server.sent(read)).toHaveLength(asked);                // its page is not asked for again
    });
});

describe("a dialog closed anyway while its change is on its way, then another page (FX132)", () => {
  // closed by the browser itself (a second Escape, the focus outside it - FX20): the person may then choose a page
  function closedAnyway(id) {
    document.activeElement.blur();
    pressEscape({ held: false });
    expect($(id).open).toBe(false);
  }
  // ... with the words each says there (item 16 (g): said in the toast, never dropped - was FX132's N844)
  const CHANGES = [
    ["Mark reviewed", REVIEWED, { body: { status: "reviewed" } }, [list(entry())], async () => {
      await tap("Mark reviewed");
      $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(200);
      closedAnyway("review-dlg");
    }, "Marked as reviewed. It is on the Reviewed list now."],
    ["Allow until", ALLOW, { body: { status: "allowed", allowance: LISTED } }, [list(entry())], async () => {
      await tap("Allow until");
      $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(200);
      closedAnyway("allow-dlg");
    }, "Allowed. While it lasts, the entry is on the Allowed list - with Remove."],
    ["Remove", REMOVE, { body: { status: "removed" } }, [list(), list(entry({ allowances: [LISTED] }))], async () => {
      await tap("Allowed");
      document.querySelector("#rv-list .allowances button").click();
      await wait(200);
      await tap("Yes, remove it", $("remove-dlg"));
      closedAnyway("remove-dlg");
    }, "Removed. From the next sign-in or request it lets nothing through; the person is told."],
  ];
  test.each(CHANGES)("%s: the lists are not read again, nothing is drawn or focused - what was done said in the toast",
    async (_, key, answer, before, change, words) => {
      const held = deferred();
      await admin({ [REVIEW]: before, [key]: () => held.promise, [EMPLOYEES]: { body: [] } });
      await tap("Activity");
      await change();
      await tap("Employees");
      const asked = server.sent(REVIEW).length, focus = document.activeElement, said = heard();
      held.resolve(answer);
      await wait(400);
      expect([current(), heading(), document.activeElement]).toEqual(["Employees", "Employees", focus]);
      expect(said()).toEqual([`toast: ${withF8(words)}`]);
      expect(server.sent(REVIEW)).toHaveLength(asked);
    });

  test("Reset two-step sign-in: the employee's page is not read again, nothing is drawn or focused - what was done "
    + "said in the toast", async () => {
      const held = deferred();
      await admin({ [RESET]: () => held.promise });
      await tap("Employees");
      await tap("View", $("admbody"));
      await tap("Reset two-step sign-in");
      $("rc").value = "123456";
      $("reset-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(200);
      closedAnyway("reset-dlg");
      await tap("Policies");
      const asked = server.sent(DETAIL).length, focus = document.activeElement, said = heard();
      held.resolve({ body: { id: "u1", email: ANN.email, two_step: false } });
      await wait(400);
      expect([current(), heading(), document.activeElement]).toEqual(["Policies", "Policies", focus]);
      expect(said()).toEqual([`toast: ${withF8("Two-step sign-in was reset for ann@example.test - their sign-ins have "
        + "ended, and they set it up again at their next sign-in.")}`]);
      expect(server.sent(DETAIL)).toHaveLength(asked);
    });
});

describe("the focus after a page that came late (FX132)", () => {
  test("Try again on the overview's card, then another page: the focus is not taken to its heading", async () => {
    const held = deferred();
    await admin({ [OVERVIEW_READ]: [BUSY, () => held.promise] });
    expect(heading()).toBe("The overview could not be loaded");
    await tap("Try again", $("admbody"));
    await tap("Employees");
    await lateAnswer(held, OVERVIEW, "Employees", "Employees");
  });

  test("Try again on the activity's card, then another page: the focus is not taken to its heading", async () => {
    const held = deferred();
    await admin({ [REVIEW]: [BUSY, () => held.promise] });
    await tap("Activity");
    expect(heading()).toBe("The activity could not be loaded");
    await tap("Try again", $("admbody"));
    await tap("Employees");
    await lateAnswer(held, list(entry()), "Employees", "Employees");
  });

  test("signed in already at the start, another page chosen while the overview loads: its heading is not focused",
    async () => {
      const held = deferred();
      await admin({ [OVERVIEW_READ]: () => held.promise });
      await tap("Employees");
      await lateAnswer(held, OVERVIEW, "Employees", "Employees");
    });
});
