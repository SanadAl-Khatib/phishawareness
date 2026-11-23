// FX42, the portal page's half (Phase 7b's a11y review A7, N459 - WCAG 1.3.1; 7a's A5 again): the country picker's
// two lists - the countries listed so far and a search's matches - keep their list semantics. They are `ul.plain-list`
// (no bullets), and WebKit drops the list role of an unbulleted list: VoiceOver gave no "list, 3 items". As the
// page's other lists (sec-list, allowances, the recovery codes): role="list".
import { CSS, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US, CA] }, allowances: [] };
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

test("the countries listed and a search's matches are lists to a screen reader (FX42, A7)", async () => {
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
  const listed = $("allow-listed");
  expect([listed.tagName, listed.getAttribute("role"), listed.children.length]).toEqual(["UL", "list", 2]);
  const f = $("allow-find");
  f.value = "ge";
  f.dispatchEvent(new Event("input", { bubbles: true }));
  const found = $("allow-matches").querySelector("ul");
  expect([found.getAttribute("role"), found.children.length > 1]).toEqual(["list", true]);
  for (const li of [...listed.children, ...found.children]) expect(li.tagName).toBe("LI");
  expect(CSS).toMatch(/ul\.plain-list\{list-style:none/);         // why it needs the role: no bullets
});
