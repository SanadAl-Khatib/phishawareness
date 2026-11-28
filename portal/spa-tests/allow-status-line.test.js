// FX94 (the front re-review's RF2-6; FX38's picker against the page's say()): with "Chosen countries" the "Allow until"
// dialog keeps ONE role="status" - its own line (#allow-status). The picker's found line (#allow-found) is a polite live
// region without the role (the console's N571), so App.say() - which writes a status into the top dialog's FIRST
// [role="status"] - reaches the dialog's own line: "Allowing..." and the Escape sentence are said above the buttons, and
// an answer's say('') no longer wipes what the search found.
import { deferred, loadPortal, portalServer, pressEscape, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ALLOW = "POST /api/portal/admin/activity/review/e1/allow";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const ALLOWING = "Allowing...";
const WAIT = "Wait a moment - it is being allowed.";
const FOUND = "1 country matches.";
const BAD_DATE = "Pick a date from today to 30 days from now, by your organisation's own days.";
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
// The Activity page, "Allow until" on ann's entry, "Chosen countries", a search that found Canada.
async function pickerFound(answer) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [ANN], time_zone: null } },
                          [ALLOW]: answer });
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
  const f = $("allow-find");
  f.focus();
  f.value = "canad";
  f.dispatchEvent(new Event("input", { bubbles: true }));
  await wait(200);
  expect($("allow-found").textContent).toBe(FOUND);
}
function submitAllow() {
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe("the Allow until dialog keeps one status line with the picker shown (FX94)", () => {
  test("one role=status - the dialog's own; the found line is a polite region of its own", async () => {
    await pickerFound({ body: {} });
    expect([...$("allow-dlg").querySelectorAll('[role="status"]')].map((r) => r.id)).toEqual(["allow-status"]);
    const found = $("allow-found");
    expect([found.getAttribute("role"), found.getAttribute("aria-live"), found.getAttribute("aria-atomic")])
      .toEqual([null, "polite", "true"]);
  });

  test("Allow pressed (held): 'Allowing...' in the dialog's own line; Escape's sentence there too", async () => {
    const held = deferred();
    await pickerFound(() => held.promise);
    await submitAllow();
    expect($("allow-status").textContent).toBe(ALLOWING);          // was: in #allow-found
    expect($("allow-found").textContent).toBe(FOUND);                 // what the search found stays
    expect(pressEscape()).toBe(true);
    await wait(200);
    expect($("allow-dlg").open).toBe(true);                           // not while it is being allowed
    expect($("allow-status").textContent).toBe(WAIT);                 // was: in #allow-found
    expect($("allow-found").textContent).toBe(FOUND);
    held.resolve({ body: { status: "allowed", allowance: { id: "a1", scope: "listed", countries: ["US"],
                                                           until: "2026-11-27T00:00:00+00:00",
                                                           granted_by: "boss@acme.test" } } });
    await wait(400);
    expect($("allow-dlg").open).toBe(false);
  });

  test("a refusal: said in the alert, the dialog's line emptied - and the search's line keeps what it found",
    async () => {
      await pickerFound({ status: 422, body: { detail: BAD_DATE } });
      await submitAllow();
      expect($("allow-err").textContent).toBe(BAD_DATE);
      expect($("allow-status").textContent).toBe("");                 // "Allowing..." taken back
      expect($("allow-found").textContent).toBe(FOUND);               // was: wiped by say('')
    });
});
