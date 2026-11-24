// FX97 (the front re-review's RF2-9; the manager's N623), the portal page: "Allow until" with All countries when
// PhishAwareness refuses to be told of the wider allowance (its 403, 404 or 422 - FX34's `_tell_wider`). PhishAwareness
// had checked - and used - the administrator's code first; the portal's 403 said "the code you typed has been used",
// but the page kept the code: Allow again was a replay, counted as a wrong code on the administrator's own lock. The
// refusal now carries `code` "not_told", and the page spends the code for it exactly as for `day_full`: the field
// emptied, the refusal said at the field, the focus back in it. A 403 with no such code (refused before the code was
// checked - your own entry) keeps the code; with Chosen countries (no code typed) the refusal is said as before.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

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
// the portal's sentences (routes_admin.ALLOW_REFUSED_CODE / ALLOW_REFUSED / OWN_ENTRY)
const REFUSED_CODE = "PhishAwareness refused to tell your other administrators of this wider choice, so nothing was "
  + "allowed - the code you typed has been used. Check the PhishAwareness connection under Settings, then sign in "
  + "again. You can still allow \"These countries only\".";
const REFUSED = "PhishAwareness refused to tell your other administrators of this wider choice, so nothing was "
  + "allowed. Check the PhishAwareness connection under Settings, then sign in again. You can still allow \"These "
  + "countries only\".";
const OWN_ENTRY = "Nobody approves their own sign-in - another administrator must.";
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
                          [ALLOW]: answers });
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

describe("All countries, and PhishAwareness refuses to be told (FX97 - N623)", () => {
  test("403 not_told: the code spent - emptied, said at the field, the focus in it; nothing replayed", async () => {
    await allowDialog([{ status: 403, body: { detail: REFUSED_CODE, code: "not_told" } }], "any");
    $("allow-code").value = "123456";
    await allow();
    expect($("allow-code").value).toBe("");                          // was: 123456, kept
    expect($("allow-err").textContent).toBe(REFUSED_CODE);
    expect($("allow-code").hasAttribute("aria-invalid")).toBe(false);   // not a wrong code: the field not marked
    expect(document.activeElement).toBe($("allow-code"));
    await allow();                                                  // an empty field: nothing sent again
    expect(server.sent(ALLOW).map((r) => r.json().code)).toEqual(["123456"]);   // was: ["123456", "123456"]
  });

  test("a 403 with no such code (refused before the code was checked): the code kept, said in the alert",
    async () => {
      await allowDialog([{ status: 403, body: { detail: OWN_ENTRY } }], "any");
      $("allow-code").value = "123456";
      await allow();
      expect($("allow-code").value).toBe("123456");
      expect($("allow-err").textContent).toBe(OWN_ENTRY);
      expect(document.activeElement).toBe($("allow-err"));
    });

  test("chosen countries, refused to be told: no code to spend - said in the alert as before", async () => {
    await allowDialog([{ status: 403, body: { detail: REFUSED, code: "not_told" } }], "chosen");
    const f = $("allow-find");                                      // Canada too: wider than the entry
    f.focus();
    f.value = "canad";
    f.dispatchEvent(new Event("input", { bubbles: true }));
    await wait(200);
    const ca = document.querySelector('input[name="allow-country"][value="CA"]');
    ca.focus();
    ca.click();
    ca.dispatchEvent(new Event("change", { bubbles: true }));
    await allow();
    expect(server.sent(ALLOW)[0].json().countries).toEqual(["US", "CA"]);
    expect($("allow-err").textContent).toBe(REFUSED);
    expect(document.activeElement).toBe($("allow-err"));
  });
});
