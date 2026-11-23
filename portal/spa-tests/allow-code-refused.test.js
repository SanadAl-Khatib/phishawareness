// FX43, the portal page's half (Phase 7b's a11y review A8, N460 - the page's own code-form rule, 6c's A3 / FX13):
// "Allow until" with All countries says a refusal of YOUR code at its field, as the page's other code forms do
// (App.refusedAt): a wrong code marks the field - its own error line, aria-invalid - and the focus goes back into it
// for the next code (it went to the dialog's alert, five stops away, while the next code ran out). A refusal that
// is about the code but finds nothing wrong in it (the code to go on came first; a lock) is said in the alert, the
// focus back in the field, the field not marked. Any other refusal stays in the dialog's alert with the focus on it -
// and is shown there even after a wrong code was heard (not seen twice) in that alert.
import { deferred, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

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
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const wrong = { status: 403, body: { detail: WRONG, code: "wrong_code" } };
const LOCKED = { status: 429, body: { detail: "Too many wrong codes.", code: "locked", until: "2026-11-19T09:15:00+00:00" } };
const BAD_DAY = { status: 422, body: { detail: "Pick a date from today to 30 days from now, by your organisation's own days." } };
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
async function allowAny(answers) {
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
  choose("any");
}
function choose(value) {
  const radio = document.querySelector(`input[name="allow-scope"][value="${value}"]`);
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
// Allow pressed: the focus on the dialog's Allow, the form sent (as a click on it does)
async function allow(code) {
  if (code !== undefined) $("allow-code").value = code;
  const button = $("allow-dlg").querySelector('button[type="submit"]');
  button.focus();
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
}
const marked = () => [$("allow-code-error").textContent, $("allow-code").getAttribute("aria-invalid")];
const alertShown = () => [$("allow-err").textContent, !$("allow-err").classList.contains("sr-only")];

describe("a refusal of your code in Allow until (FX43, A8)", () => {
  test("a wrong code: said at the field - marked, the focus back in it, emptied; heard in the alert", async () => {
    await allowAny([wrong]);
    await allow("111111");
    expect(marked()).toEqual([WRONG, "true"]);                      // was: [ '', null ]
    expect(document.activeElement).toBe($("allow-code"));           // was: the dialog's alert
    expect($("allow-code").value).toBe("");
    expect(alertShown()).toEqual([WRONG, false]);                   // heard, not seen twice
    expect($("allow-dlg").open).toBe(true);
  });

  test.each([
    ["the code to go on came first", "not_resent"],
    ["a lock on your codes", "locked"],
  ])("%s: said in the alert, the focus back in the field - nothing in it is wrong, it is not marked", async (_, kind) => {
    const confirm = "POST /api/portal/admin/auth/session/confirm";
    if (kind === "locked") {
      await allowAny([LOCKED]);
      await allow("111111");
      expect(alertShown()).toEqual(["Too many wrong codes. Try again after 09:15.", true]);
    } else {
      await allowAny([{ status: 401, body: { detail: "This sign-in is being used from a network it has not used "
        + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } }]);
      server.on(confirm, { body: { status: "ok" } });
      await allow("111111");
      $("cc").value = "234567";
      $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(200);
      expect(alertShown()).toEqual(["This network needed your code first, so nothing was changed - type the next code "
        + "your app shows.", true]);
    }
    expect(marked()).toEqual(["", null]);
    expect(document.activeElement).toBe($("allow-code"));
  });

  test("the next code sent: the mark goes; a lock then is shown in the alert", async () => {
    await allowAny([wrong, LOCKED]);
    await allow("111111");
    await allow("222222");
    expect(server.sent(ALLOW("e1")).map((r) => r.json().code)).toEqual(["111111", "222222"]);
    expect(marked()).toEqual(["", null]);
    expect(alertShown()).toEqual(["Too many wrong codes. Try again after 09:15.", true]);
  });

  test.each([
    ["a day out of range", BAD_DAY],
    ["your own entry", { status: 403, body: { detail: "Nobody approves their own sign-in - another administrator must." } }],
  ])("with All countries, a refusal not about the code (%s): in the alert, the focus on it - the code kept",
     async (_, refusal) => {
    await allowAny([refusal]);
    await allow("111111");
    expect(alertShown()).toEqual([refusal.body.detail, true]);
    expect(document.activeElement).toBe($("allow-err"));
    expect(marked()).toEqual(["", null]);
    expect($("allow-code").value).toBe("111111");                  // refused before the code was checked: not used
  });

  test("a refusal not about the code stays in the alert, the focus on it - shown, after a wrong code too", async () => {
    await allowAny([wrong, BAD_DAY]);
    await allow("111111");
    choose("these");                                               // the code's field goes with All countries
    await allow();
    expect(alertShown()).toEqual([BAD_DAY.body.detail, true]);     // was: in the alert, but hidden (sr-only)
    expect(document.activeElement).toBe($("allow-err"));
  });

  test("the focus moved meanwhile stays where it went", async () => {
    const held = deferred();
    await allowAny([() => held.promise]);
    await allow("111111");
    $("allow-note").focus();
    held.resolve(wrong);
    await wait(200);
    expect(marked()).toEqual([WRONG, "true"]);
    expect(document.activeElement).toBe($("allow-note"));
  });
});
