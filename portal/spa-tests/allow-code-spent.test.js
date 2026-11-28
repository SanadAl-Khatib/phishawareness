// FX46 (Phase 7b's React review R2, N463 - the page's own S2 / FX4 rule): "Allow until" with All countries empties
// your code after a 503 or no answer too, and says to type a new one. The portal checks the code at PhishAwareness
// before it tells the other administrators or keeps anything: a 503 then (PhishAwareness not told; the database busy)
// or a lost answer may come after the code was used - the field kept it ("Try again in a moment"), and Allow again
// replayed it: refused as wrong, counted on your account's lock. As the reset's dialog does: emptied, said in the
// alert - the server's words, or with no answer the page's ("... try again with a new code: the one you typed may
// have been used.") -, the focus back in the field; Allow with the field empty sends nothing.
import { NETWORK, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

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
// the portal's own sentences for this scope (routes_admin.ALLOW_UNAVAILABLE_CODE / ALLOW_BUSY_CODE)
const UNAVAILABLE_CODE = "PhishAwareness did not answer, so nothing was allowed. Try again in a moment with a new "
  + "code - the one you typed may have been used.";
const BUSY_CODE = "The server is busy, so nothing was allowed. Try again in a moment with a new code - the one "
  + "you typed has been used.";
const NO_ANSWER = "The portal did not answer - try again with a new code: the one you typed may have been used.";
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
async function allowDialog(answers) {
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
}
function choose(value) {
  const radio = document.querySelector(`input[name="allow-scope"][value="${value}"]`);
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
async function allow() {
  const button = $("allow-dlg").querySelector('button[type="submit"]');
  button.focus();
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}

describe("All countries after a 503 or no answer: your code is spent (FX46, R2)", () => {
  test.each([
    ["PhishAwareness not told (503)", { status: 503, body: { detail: UNAVAILABLE_CODE } }, UNAVAILABLE_CODE],
    ["the database busy (503)", { status: 503, body: { detail: BUSY_CODE } }, BUSY_CODE],
    ["no answer at all", NETWORK, NO_ANSWER],
  ])("%s: the field emptied, a new code asked for, the focus back in the field", async (_, refusal, said) => {
    await allowDialog([refusal]);
    choose("any");
    $("allow-code").value = "123456";
    await allow();
    expect($("allow-code").value).toBe("");                          // was: 123456, kept
    expect($("allow-err").textContent).toBe(said);
    expect(document.activeElement).toBe($("allow-code"));
    expect($("allow-dlg").open).toBe(true);
    await allow();                                                  // "Try again in a moment": nothing replayed
    expect(server.sent(ALLOW("e1")).map((r) => r.json().code)).toEqual(["123456"]);
    expect($("allow-code-error").textContent).toBe("Type the code your authenticator app shows now.");
  });

  test.each([["these"], ["chosen"]])("%s: no code to spend - a lost answer said as before, in the alert", async (scope) => {
    await allowDialog([NETWORK]);
    choose(scope);
    await allow();
    expect($("allow-err").textContent).toBe("The portal did not answer - try again.");
    expect(document.activeElement).toBe($("allow-err"));
    expect(region("oops")).toBe("");
  });
});
