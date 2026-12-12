// Phase 8, chat 56 - the review's second part: F56c-2 (the front ends' code) = A56c-6 (accessibility), LOW. A refusal
// that comes once its dialog was closed anyway (FX20) is said under the button that opened the dialog (A56-6, N1960) -
// and that opener is kept as the focus the dialog found when it opened. Where a click gives a button no focus (Safari
// on a Mac and an iPhone, Firefox on macOS) that is the page BODY: the line went after <body> - into <html>, outside
// the page's layout, `main` and every landmark - and the page was scrolled to its very end to show it. Now a line goes
// only under a control of the page (#view): never after the page body, nor beside anything outside the view (the top
// bar, the rail, `main` itself, a dialog, a control gone) - there the alert line at the page's top alone says it, as
// for a refusal no press started.
import { buttonsIn, deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait }
  from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ENTRY = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
                network: "203.0.113.0/24", at: "2026-12-05T08:15:00+00:00", count: 1, reviewed_at: null,
                reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/activity": { body: [] },
  "GET /api/portal/admin/activity/review": { body: { entries: [ENTRY], time_zone: null } },
};
const REVIEWED = "POST /api/portal/admin/activity/review/e1/reviewed";
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
let server, page, scrolled;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2026-12-05T09:00:00Z"));
  scrolled = [];
  Element.prototype.scrollIntoView = function scrollIntoView(how) { scrolled.push({ el: this, how }); };
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  delete Element.prototype.scrollIntoView;
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const lines = () => [...document.querySelectorAll(".refusal-under")];
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
async function admin(routes = {}) {
  server = portalServer({ ...READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// said in the alert line alone: nothing put beside the control named, nothing after <body>, the page not moved
async function alertAlone(words) {
  await wait(200);
  expect(region("oops")).toBe(words);
  expect(lines()).toEqual([]);
  expect(document.documentElement.lastElementChild).toBe(document.body);
  expect(scrolled).toEqual([]);
}

// The opener is now the button the click was on, not the page body the browser left the focus on (N2107 - the
// portal's twin of the console's F56c-1, dialog-opener-click.test.js): the line goes under that button again - a
// control of the page. It was the alert line alone, the opener being the body.
describe("a dialog opened by a click that gave its button no focus (F56c-2 = A56c-6, with N2107)", () => {
  test("Mark reviewed opened by a click that gave its button no focus (Safari, Firefox on macOS), closed anyway, then "
    + "refused: under that button - nothing after <body>, the page not moved to the document's end", async () => {
    const held = deferred();
    await admin({ [REVIEWED]: () => held.promise });
    button("Activity", $("sideNav")).click();
    await wait(200);
    document.activeElement.blur();                    // the click gives the button no focus: the page body has it
    const opener = button("Mark reviewed");
    opener.click();
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    document.activeElement.blur();
    pressEscape({ held: false });                     // closed by the browser itself (a second Escape - FX20)
    expect($("review-dlg").open).toBe(false);
    held.resolve(BUSY);
    await wait(200);
    expect(region("oops")).toBe(BUSY_WORDS);
    expect(lines()).toHaveLength(1);
    expect(opener.nextElementSibling).toBe(lines()[0]);
    expect(document.documentElement.lastElementChild).toBe(document.body);
    expect(scrolled).toEqual([]);                      // jsdom draws nothing: the button is not in the window (N1829)
  });
});

describe("a line goes only under a control of the page - anything else: the alert line alone", () => {
  test.each([
    ["the page body", () => document.body],
    ["main itself (the skip link's target - it can hold the focus)", () => $("main")],
    ["the top bar's Sign out", () => $("logoutBtn")],
    ["a page in the rail", () => buttonsIn($("sideNav"))[0]],
    ["a control gone from the page", () => { const b = button("↻ Run sync & escalation now"); b.remove(); return b; }],
  ])("%s", async (_, which) => {
    await admin();
    page.App.sayUnder(which(), BUSY_WORDS);
    await alertAlone(BUSY_WORDS);
  });

  test("a control of the page: its line under it (as before)", async () => {
    await admin();
    const sync = button("↻ Run sync & escalation now");
    page.App.sayUnder(sync, BUSY_WORDS);
    await wait(200);
    expect(region("oops")).toBe(BUSY_WORDS);
    expect(lines()).toHaveLength(1);
    expect(sync.nextElementSibling).toBe(lines()[0]);
    expect(lines()[0].textContent).toBe(BUSY_WORDS);
  });
});
