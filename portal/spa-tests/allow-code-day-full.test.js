// FX46 with the re-review's RF2 (Phase 7b): "Allow until" with All countries after a full day of wider allowances.
// PhishAwareness checked - and used - the administrator's code before it said the day was full (FX1's 429): the field
// kept the code, nothing said it was used, and Allow again was a replay counted as a wrong code. The refusal now
// carries `code` "day_full" and, with All countries, says the code was used: the page empties the field for it, as
// for FX46's 503 and no answer, the focus back in the field. The rate limiter's 429 (no code: nothing was checked)
// keeps the code. Every refusal that comes after the code's check spends it: a 503 (not told; busy), the day full,
// no answer; a 404 then closes the dialog (its field goes with it).
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ALLOW = (id) => `POST /api/portal/admin/activity/review/${id}/allow`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
// the portal's sentences (routes_admin.ALLOW_DAY_FULL_CODE / ALLOW_DAY_FULL) and the rate limiter's (middleware.py)
const DAY_FULL_CODE = "Nothing was allowed: in the last 24 hours your other administrators were told of as many wider "
  + "allowances as PhishAwareness tells in a day. You can still allow \"These countries only\", or try again later with "
  + "a new code - the one you typed has been used.";
const DAY_FULL = "Nothing was allowed: in the last 24 hours your other administrators were told of as many wider "
  + "allowances as PhishAwareness tells in a day. You can still allow \"These countries only\", or try again later.";
const LIMITED = "rate limit exceeded - try again shortly";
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
async function allowDialog(answers, scope) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [ANN], time_zone: null } },
                          [ALLOW("e1")]: answers });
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
  const radio = document.querySelector(`input[name="allow-scope"][value="${scope}"]`);
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
async function allow() {
  const button = $("allow-dlg").querySelector('button[type="submit"]');
  button.focus();
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

describe("All countries and a full day of wider allowances (FX46 - RF2)", () => {
  test("the day full (429 day_full): the code spent - emptied, a new one asked for, the focus in the field", async () => {
    await allowDialog([{ status: 429, body: { detail: DAY_FULL_CODE, code: "day_full" } }], "any");
    $("allow-code").value = "123456";
    await allow();
    expect($("allow-code").value).toBe("");                          // was: 123456, kept
    expect($("allow-err").textContent).toBe(DAY_FULL_CODE);
    expect(document.activeElement).toBe($("allow-code"));
    await allow();                                                  // nothing replayed
    expect(server.sent(ALLOW("e1")).map((r) => r.json().code)).toEqual(["123456"]);
  });

  test("the rate limiter's 429 (no code - nothing was checked): the code kept, said in the alert", async () => {
    await allowDialog([{ status: 429, body: { detail: LIMITED } }], "any");
    $("allow-code").value = "123456";
    await allow();
    expect($("allow-code").value).toBe("123456");
    expect($("allow-err").textContent).toBe(LIMITED);
    expect(document.activeElement).toBe($("allow-err"));
  });

  test("chosen countries, the day full: no code to spend - said in the alert as before", async () => {
    await allowDialog([{ status: 429, body: { detail: DAY_FULL, code: "day_full" } }], "chosen");
    await allow();
    expect($("allow-err").textContent).toBe(DAY_FULL);
    expect(document.activeElement).toBe($("allow-err"));
  });
});
