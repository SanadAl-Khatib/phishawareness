// FX38, the portal page's half (Phase 7b's a11y review A3, N455 - WCAG 4.1.3): the country picker says what a search
// found and what a tick did. "No other country matches that." was shown with no role, the matches were never
// counted, and a ticked match moved the focus to the search at once - its new state never heard (the only words were
// "N chosen - at most 30."). Now one polite status line under the search says what it found - "1 country matches.",
// "4 countries match.", "No other country matches that.", "12 shown - type more of the name to see the others." -
// emptied and said a moment later, as the page's say(): the same words again are heard again; and a ticked match is
// named in the count line: "Canada (CA) added - 2 chosen - at most 30.".
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const NONE = "No other country matches that.";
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
async function picker() {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [ANN], time_zone: null } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  for (const label of ["Activity", "Allow until"]) {
    const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === label);
    b.focus();
    b.click();
    await wait(200);
  }
  const radio = document.querySelector('input[name="allow-scope"][value="chosen"]');
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
function find(typed) {
  const f = $("allow-find");
  f.focus();
  f.value = typed;
  f.dispatchEvent(new Event("input", { bubbles: true }));
}
function tick(code) {
  const b = document.querySelector(`input[name="allow-country"][value="${code}"]`);
  b.focus();
  b.click();
  b.dispatchEvent(new Event("change", { bubbles: true }));
}
// What the picker's live regions say now - what a screen reader hears of it.
const heard = () => [...$("allow-more").querySelectorAll('[role="status"], [aria-live]')]
  .map((r) => r.textContent.trim()).filter(Boolean);
const matches = () => $("allow-matches").querySelectorAll('input[name="allow-country"]').length;

describe("the picker says what a search found (FX38, A3)", () => {
  test.each([
    ["canad", "1 country matches.", 1],
    ["united", "4 countries match.", 4],                            // United States is listed already
    ["zzz", NONE, 0],
    ["a", "12 shown - type more of the name to see the others.", 12],
  ])("%s: %s", async (typed, said, shown) => {
    await picker();
    find(typed);
    await wait(200);
    expect(heard()).toEqual([said, "1 chosen - at most 30."]);     // was: the count alone
    expect(matches()).toBe(shown);
    expect($("allow-matches").textContent).not.toContain(NONE);     // said once, in the line
  });

  test("one polite status line, under the search, empty until something is typed", async () => {
    await picker();
    const line = $("allow-find").nextElementSibling;
    // polite, not role="status": the dialog's one status line is its own #allow-status (FX94, N571)
    expect([line.id, line.getAttribute("aria-live")]).toEqual(["allow-found", "polite"]);
    expect(line.textContent).toBe("");
    find("zzz");
    await wait(200);
    expect(line.textContent).toBe(NONE);
    find("");
    await wait(200);
    expect([line.textContent, $("allow-matches").textContent]).toEqual(["", ""]);
  });

  test("emptied, then said a moment later: the same words again are heard again", async () => {
    await picker();
    find("zzz");
    await wait(200);
    expect(heard()).toContain(NONE);
    find("zzzz");
    expect(heard()).not.toContain(NONE);                            // emptied at once ...
    await wait(200);
    expect(heard()).toContain(NONE);                                // ... then said again
  });

  test("a newer search cancels a waiting one: the search emptied meanwhile says nothing", async () => {
    await picker();
    find("zzz");
    find("");                                                       // before the first was said
    await wait(200);
    expect(heard()).toEqual(["1 chosen - at most 30."]);
  });

  test("a match ticked: named in the count line, the focus back in the search, the line emptied", async () => {
    await picker();
    find("canad");
    await wait(200);
    tick("CA");
    expect($("allow-count").textContent).toBe("Canada (CA) added - 2 chosen - at most 30.");
    expect(document.activeElement).toBe($("allow-find"));
    await wait(200);
    expect(heard()).toEqual(["Canada (CA) added - 2 chosen - at most 30."]);
  });

  test("a listed box ticked or unticked in place: the count alone - the box says its own state", async () => {
    await picker();
    tick("US");
    expect($("allow-count").textContent).toBe("0 chosen - at most 30.");
    tick("US");
    expect($("allow-count").textContent).toBe("1 chosen - at most 30.");
    expect(document.activeElement).toBe(document.querySelector('input[name="allow-country"][value="US"]'));
  });
});
