// Phase 8, chat 56 - the review's second part: the manager's call N1829 on the code reviewer's question 2 (= A56c-5,
// accessibility, LOW). Since A56-8 / B5-4 the line under a control pressed is brought into view once its refusal is
// said (N1956) - whatever the person did meanwhile: someone who pressed Test connection and scrolled on to read the
// settings, or whose refusal came after a dialog was closed anyway, was thrown back to the control when the late
// answer came. Now the page moves to the line only when its control was in the window when the refusal came - the
// person is there (B5-4: the button in sight, its line pushed under the window's foot by the alert line's words); a
// control out of the window then: nothing moves - the alert line at the page's top says it, and a screen reader hears
// it; the line is still under the control, for when the person comes back. The same rule as a toast's (clearOfToasts:
// only a control in the window). jsdom draws nothing: where a control is, is given by the test (the window is 768 px
// tall); the scroll is the browser's own (scrollIntoView, recorded).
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
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
};
const TEST = "POST /api/portal/admin/settings/test";
const FAILED_ANSWER = { body: { ok: false, error: "no answer" } };
const FAILED = "Connection test failed: no answer";
const REVIEWED = "POST /api/portal/admin/activity/review/e1/reviewed";
const BUSY_WORDS = "The server is busy - try again in a moment.";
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
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
const lineUnder = (el) => (el.nextElementSibling && el.nextElementSibling.classList.contains("refusal-under")
  ? el.nextElementSibling.textContent : null);
// where a control is drawn: its top and its foot in the window
const at = (el, top, bottom) => { el.getBoundingClientRect = () => ({ top, bottom, height: bottom - top, left: 0,
                                                                         right: 0, width: 0 }); };
async function press(el) {
  el.focus();
  el.click();
  await wait(200);
}
async function admin(routes = {}) {
  server = portalServer({ ...READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function testButton(routes) {
  await admin(routes);
  await press(button("Settings", $("sideNav")));
  return button("Test connection");
}

describe("the control in the window when its refusal came: the line is brought into view (B5-4, as before)", () => {
  test.each([["wholly in the window", 600, 640], ["partly in it - its foot under the window's foot", 740, 790]])(
    "Test connection failed, its button %s: its line brought into view, the focus left on it",
    async (_, top, bottom) => {
      const test = await testButton({ [TEST]: FAILED_ANSWER });
      at(test, top, bottom);
      await press(test);
      expect(region("oops")).toBe(FAILED);
      expect(scrolled.map((s) => [s.el, s.how])).toEqual([[test.nextElementSibling, { block: "nearest" }]]);
      expect(document.activeElement).toBe(test);
    });

  test("in the window when the refusal came, pushed out of it a moment later by the alert line's own words (no "
    + "scroll anchoring): still brought into view - that move was the page's, not the person's", async () => {
    const test = await testButton({ [TEST]: FAILED_ANSWER });
    // drawn 30 px above the window's foot; the alert line's words, once set, push it 60 px down - below the window
    test.getBoundingClientRect = () => ($("oops").textContent
      ? { top: 798, bottom: 838, height: 40, left: 0, right: 0, width: 0 }
      : { top: 738, bottom: 778, height: 40, left: 0, right: 0, width: 0 });
    await press(test);
    expect(region("oops")).toBe(FAILED);
    expect(scrolled.map((s) => s.el)).toEqual([test.nextElementSibling]);
  });
});

describe("the control out of the window when its refusal came: nothing moves (N1829)", () => {
  test.each([["above the window - the person scrolled on to read the settings", -300, -260],
             ["below the window - the person scrolled back up", 900, 940]])(
    "Test connection answered late, its button %s: nothing moves - the alert line says it, the line is under the "
    + "button", async (_, top, bottom) => {
      const held = deferred();
      const test = await testButton({ [TEST]: () => held.promise });
      at(test, 600, 640);                             // pressed in sight
      await press(test);
      at(test, top, bottom);                          // then the person scrolled away while it was on its way
      held.resolve(FAILED_ANSWER);
      await wait(300);
      expect(region("oops")).toBe(FAILED);
      expect(lineUnder(test)).toBe(FAILED);
      expect(scrolled).toEqual([]);
    });

  test("a dialog closed anyway (Mark reviewed), its opener scrolled out of the window before the refusal came: "
    + "nothing moves", async () => {
    const held = deferred();
    await admin({ [REVIEWED]: () => held.promise });
    await press(button("Activity", $("sideNav")));
    const opener = button("Mark reviewed");
    await press(opener);
    $("review-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    document.activeElement.blur();
    pressEscape({ held: false });                     // closed by the browser itself (a second Escape - FX20)
    at(opener, -500, -460);                           // the person scrolled on, down the list
    held.resolve({ status: 503, body: { detail: BUSY_WORDS } });
    await wait(400);
    expect(region("oops")).toBe(BUSY_WORDS);
    expect(lineUnder(opener)).toBe(BUSY_WORDS);
    expect(scrolled).toEqual([]);
  });
});
