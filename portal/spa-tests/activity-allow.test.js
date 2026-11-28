// "Allow until", Remove and the countries on the portal's Activity review (Phase 7b, N191, N212-N214 - the
// console's N391-N394 for the portal's page): a sign-in Block stopped can be allowed until the end of a day -
// from the countries that were outside then, chosen ones (a picker, 1 to 30) or all countries (with the
// administrator's own code); each entry says where its network was, with IPinfo's credit line where the
// lookup service's answer shows; an allowance stays on its entry with Remove (asked first), and the entries
// an allowance is active on have a list of their own.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { CSS, SOURCE, deferred, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ACTIVITY = "GET /api/portal/admin/activity";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = (id) => `POST /api/portal/admin/activity/review/${id}/allow`;
const REMOVE = (id) => `POST /api/portal/admin/activity/review/allowances/${id}/remove`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const AT = "2026-11-19T08:15:00+00:00";
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const FR = { code: "FR", name: "France (FR)" };
const UNKNOWN = { code: "unknown", name: "an unknown country" };
const STOPPED = "Stopped: a sign-in from outside the trusted countries";
const TITLE = "Allow sign-ins from outside the trusted countries?";
const ALLOWED = "Allowed. While it lasts, the entry is on the Allowed list - with Remove.";
const REMOVED = "Removed. From the next sign-in or request it lets nothing through; the person is told.";
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const CREDIT = "IP address data is powered by IPinfo";
const entry = (id, extra = {}) => ({ id, account: "ann@example.test", kind: "blocked_country", high: true,
                                     browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1,
                                     reviewed_at: null, reviewed_by: null, note: null,
                                     country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const ANN = entry("e1");
const entries = (...list) => ({ body: { entries: list } });
const UNTIL = "2026-11-26T22:59:59+00:00";
const LISTED = { id: "a1", scope: "listed", countries: ["US", "CA"], until: UNTIL, granted_by: "boss2@acme.test" };
const ANY = { id: "a2", scope: "any", countries: null, until: UNTIL, granted_by: "boss2@acme.test" };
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
const button = (label, root = $("view")) => [...root.querySelectorAll("button")]
  .find((b) => b.textContent.trim() === label);
async function tap(label, root) {
  const b = button(label, root);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
const items = () => [...document.querySelectorAll("#rv-list > li")].map(text);
const allowDlg = () => $("allow-dlg");
const removeDlg = () => $("remove-dlg");
const states = () => server.sent(REVIEW).map((r) => r.query.get("state"));
// An organisation administrator on the Activity page.
async function activityPage(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          [ACTIVITY]: { body: [] }, [REVIEW]: entries(ANN), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
}
function choose(value) {
  const radio = document.querySelector(`input[name="allow-scope"][value="${value}"]`);
  radio.click();                                     // checks it; the change event follows
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
function find(typed) {
  const f = $("allow-find");
  f.focus();
  f.value = typed;
  f.dispatchEvent(new Event("input", { bubbles: true }));
}
const boxes = (root) => [...root.querySelectorAll('input[name="allow-country"]')]
  .map((b) => `${b.closest("label").textContent.trim()}${b.checked ? " [x]" : ""}${b.disabled ? " (off)" : ""}`);
function tick(code) {
  const b = document.querySelector(`input[name="allow-country"][value="${code}"]`);
  b.focus();                                         // a click puts the focus on the box (jsdom's click does not)
  b.click();
  b.dispatchEvent(new Event("change", { bubbles: true }));
}
function submitAllow() {
  allowDlg().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe("where each entry's network was (N391)", () => {
  test("a stopped sign-in: its words, where it was, what was outside - and Allow until", async () => {
    await activityPage();
    expect(items()).toEqual([`ann@example.test High risk ${STOPPED} Firefox, network 203.0.113.0/24. `
      + "19 November 2026 at 08:15. Where: United States (US). Outside the trusted countries: United States (US). "
      + "Mark reviewed Allow until"]);
    expect(button("Allow until").getAttribute("aria-describedby")).toBe("rv-e1");
    expect(document.querySelector("#rv .credit")).toBeNull();                 // no lookup answer shown
  });

  test("a sign-in let in from outside (Alert): its words, no Allow until", async () => {
    await activityPage({ [REVIEW]: entries(entry("e1", { kind: "outside_country" })) });
    expect(items()[0]).toContain("Signed in from outside the trusted countries");
    expect(button("Allow until")).toBeUndefined();
  });

  test("the lookup service's answer, when it differs: both said, and IPinfo's credit line once", async () => {
    const placed = { files: US, lookup: CA, outside: [US, CA] };
    await activityPage({ [REVIEW]: entries(entry("e1", { country: placed }), entry("e2", { country: placed })) });
    expect(items()[0]).toContain("Where: registered in United States (US); the lookup service places it in Canada "
      + "(CA). Outside the trusted countries: United States (US) and Canada (CA).");
    const credit = document.querySelectorAll("#rv .credit");
    expect(credit).toHaveLength(1);
    expect(text(credit[0])).toBe(CREDIT);
    expect(credit[0].querySelector("a").getAttribute("href")).toBe("https://ipinfo.io");
    expect(credit[0].querySelector("a").textContent).toBe("IPinfo");
  });

  test.each([
    ["agrees", US], ["names no country", { code: "none", name: "no country" }],
  ])("the lookup service %s: the registries' answer alone, no credit line", async (_, lookup) => {
    await activityPage({ [REVIEW]: entries(entry("e1", { country: { files: US, lookup, outside: [US] } })) });
    expect(items()[0]).toContain("Where: United States (US). Outside");
    expect(document.querySelector("#rv .credit")).toBeNull();
  });

  test("another kind: where its network is, nothing outside; none known: nothing said", async () => {
    await activityPage({ [REVIEW]: entries(
      entry("e1", { kind: "new_device", high: false, country: { files: FR, lookup: null, outside: [] } }),
      entry("e2", { kind: "new_device", high: false, country: null })) });
    expect(items()[0]).toContain("08:15. Where: France (FR). Mark reviewed");
    expect(items()[1]).toContain("08:15. Mark reviewed");
    expect(items()[1]).not.toContain("Where");
  });

  test("Allow until is on a stopped entry of the Reviewed list too", async () => {
    await activityPage({ [REVIEW]: [entries(), entries(entry("e1", { reviewed_at: AT, reviewed_by: "x@acme.test" }))] });
    await tap("Reviewed");
    expect(button("Allow until")).toBeDefined();
    expect(button("Mark reviewed")).toBeUndefined();
  });
});

describe("the Allowed list and an entry's allowances (N394, N214)", () => {
  test("a third list: what an allowance is active on - each allowance with Remove", async () => {
    await activityPage({ [REVIEW]: [entries(), entries(entry("e1", { allowances: [LISTED, ANY] }))] });
    await tap("Allowed");
    expect(states()).toEqual(["open", "allowed"]);
    expect(button("Allowed").getAttribute("aria-pressed")).toBe("true");
    const said = [...document.querySelectorAll("#rv-list .allowances li")].map(text);
    expect(said).toEqual([
      "Allowed from United States (US) and Canada (CA) until the end of 26 November 2026 - by boss2@acme.test. Remove",
      "Allowed from any country until the end of 26 November 2026 - by boss2@acme.test. Remove"]);
    const remove = document.querySelector("#rv-list .allowances button");
    expect(remove.getAttribute("aria-describedby")).toBe("allowance-a1");
    expect(text($("allowance-a1"))).toContain("Allowed from United States (US)");
  });

  test("nothing allowed now: said so", async () => {
    await activityPage({ [REVIEW]: [entries(ANN), entries()] });
    await tap("Allowed");
    expect($("rv").textContent).toContain("No allowance is active now.");
  });
});

describe("Allow until (N392, N212, N213)", () => {
  test("the dialog: the entry, three choices - these first -, a week on, a note; Cancel gives the focus back", async () => {
    await activityPage();
    await tap("Allow until");
    const d = allowDlg();
    expect(d.open).toBe(true);
    expect($("allow-h").textContent).toBe(TITLE);
    expect(d.getAttribute("aria-labelledby")).toBe("allow-h");
    expect(d.getAttribute("aria-describedby")).toBe("allow-p");
    expect($("allow-p").textContent).toBe(`${STOPPED} - ann@example.test, 19 November 2026 at 08:15.`);
    expect(text(d.querySelector("fieldset legend"))).toBe("Allow sign-ins from");
    const radios = [...d.querySelectorAll('input[name="allow-scope"]')];
    expect(radios.map((r) => [r.value, text(r.closest("label")), r.checked])).toEqual([
      ["these", "These countries only: United States (US)", true], ["chosen", "Chosen countries", false],
      ["any", "All countries", false]]);
    expect(document.activeElement).toBe(radios[0]);
    expect($("allow-date").value).toBe("2026-11-26");
    expect(document.querySelector('label[for="allow-date"]').textContent).toBe("Until the end of");
    expect($("allow-date-hint").textContent).toBe("At most 30 days from today, by your organisation's own days.");
    expect(document.querySelector('label[for="allow-note"]').textContent).toBe("Note (optional)");
    expect($("allow-code")).toBeNull();                                       // only for all countries
    expect($("allow-find")).toBeNull();
    await tap("Cancel", d);
    expect(d.open).toBe(false);
    expect(document.activeElement).toBe(button("Allow until"));
    expect(server.sent(ALLOW("e1"))).toEqual([]);
  });

  test("these countries: one step - the dialog goes, the list comes again, it is said", async () => {
    await activityPage({ [ALLOW("e1")]: { body: { status: "allowed", allowance: LISTED } } });
    await tap("Allow until");
    await submitAllow();
    expect(server.sent(ALLOW("e1")).map((r) => r.json())).toEqual([{ scope: "these", until: "2026-11-26" }]);
    expect(server.sent(ALLOW("e1"))[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(allowDlg().open).toBe(false);
    expect(states()).toEqual(["open", "open"]);
    expect(document.activeElement).toBe($("rv-h"));
    expect(region("say")).toBe(ALLOWED);
  });

  test("the date and the note go with it", async () => {
    await activityPage({ [ALLOW("e1")]: { body: { status: "allowed", allowance: LISTED } } });
    await tap("Allow until");
    $("allow-date").value = "2026-12-01";
    $("allow-note").value = "  Asked her - she is travelling.  ";
    await submitAllow();
    expect(server.sent(ALLOW("e1"))[0].json()).toEqual({ scope: "these", until: "2026-12-01",
                                                         note: "Asked her - she is travelling." });
  });

  test("chosen countries: the stopped ones ticked; a search adds one - the focus back to the search", async () => {
    await activityPage({ [ALLOW("e1")]: { body: { status: "allowed", allowance: LISTED } } });
    await tap("Allow until");
    choose("chosen");
    expect(text(document.querySelector("#allow-more legend"))).toBe("The countries to allow (1 to 30)");
    expect(boxes($("allow-listed"))).toEqual(["United States (US) [x]"]);
    expect($("allow-count").textContent).toBe("1 chosen - at most 30.");
    expect($("allow-count").getAttribute("aria-live")).toBe("polite");
    expect(document.querySelector('label[for="allow-find"]').textContent).toBe("Find a country by name or code");
    find("canad");
    expect(boxes($("allow-matches"))).toEqual(["Canada (CA)"]);
    tick("CA");
    expect(boxes($("allow-listed"))).toEqual(["United States (US) [x]", "Canada (CA) [x]"]);
    expect(document.activeElement).toBe($("allow-find"));
    expect(boxes($("allow-matches"))).toEqual([]);                            // listed now, not a match
    expect($("allow-count").textContent).toBe("Canada (CA) added - 2 chosen - at most 30.");      // FX38
    await submitAllow();
    expect(server.sent(ALLOW("e1"))[0].json()).toEqual({ scope: "chosen", countries: ["US", "CA"],
                                                         until: "2026-11-26" });
  });

  test("a search finds by name or code, at most 12 - or says none matches", async () => {
    await activityPage();
    await tap("Allow until");
    choose("chosen");
    find("de");
    const found = boxes($("allow-matches"));
    expect(found.length).toBeLessThanOrEqual(12);
    expect(found).toContain("Germany (DE)");                                  // by its code
    expect(found).toContain("Bangladesh (BD)");                               // by its name
    find("a");
    expect(boxes($("allow-matches"))).toHaveLength(12);                      // never more
    find("zzz");
    await wait(200);                                                          // FX38: in its status line
    expect($("allow-found").textContent).toBe("No other country matches that.");
    expect($("allow-matches").textContent.trim()).toBe("");
    find("");
    expect($("allow-matches").textContent.trim()).toBe("");
  });

  test("an unknown country is not ticked - these covers it; a box unticked stays; none chosen: nothing sent", async () => {
    await activityPage({ [REVIEW]: entries(entry("e1", { country: { files: null, lookup: null,
                                                                       outside: [US, UNKNOWN] } })) });
    await tap("Allow until");
    expect(text(document.querySelector('input[value="these"]').closest("label")))
      .toBe("These countries only: United States (US) and an unknown country");
    choose("chosen");
    expect(boxes($("allow-listed"))).toEqual(["United States (US) [x]"]);
    tick("US");
    expect(boxes($("allow-listed"))).toEqual(["United States (US)"]);
    expect(document.activeElement).toBe(document.querySelector('input[name="allow-country"][value="US"]'));   // in place
    expect($("allow-count").textContent).toBe("0 chosen - at most 30.");
    await submitAllow();
    expect(server.sent(ALLOW("e1"))).toEqual([]);
    expect($("allow-err").textContent).toBe("Choose at least one country.");
    expect(document.activeElement).toBe($("allow-err"));
  });

  test("at 30 chosen no other can be ticked", async () => {
    const codes = ["AD", "AE", "AF", "AG", "AI", "AL", "AM", "AO", "AQ", "AR", "AS", "AT", "AU", "AW", "AX", "AZ",
                   "BA", "BB", "BD", "BE", "BF", "BG", "BH", "BI", "BJ", "BL", "BM", "BN", "BO", "BQ"];
    const outside = codes.map((code) => ({ code, name: code }));
    await activityPage({ [REVIEW]: entries(entry("e1", { country: { files: US, lookup: null, outside } })) });
    await tap("Allow until");
    choose("chosen");
    expect($("allow-count").textContent).toBe("30 chosen - at most 30.");
    find("united");
    expect(boxes($("allow-matches")).every((b) => b.endsWith("(off)"))).toBe(true);
    tick("AD");                                                               // one less: free again
    expect(boxes($("allow-matches")).some((b) => b.endsWith("(off)"))).toBe(false);
  });

  test("all countries needs your code - the field shows only then; none typed: nothing sent", async () => {
    await activityPage();
    await tap("Allow until");
    choose("any");
    expect(document.querySelector('label[for="allow-code"]').textContent).toBe("Your code from your authenticator app");
    expect($("allow-code-hint").textContent).toBe("All countries switches Block off for this person until then, so "
      + "it needs your own code.");
    expect($("allow-code").getAttribute("autocomplete")).toBe("one-time-code");
    await submitAllow();
    expect(server.sent(ALLOW("e1"))).toEqual([]);
    expect($("allow-code-error").textContent).toBe("Type the code your authenticator app shows now.");
    expect(document.activeElement).toBe($("allow-code"));
    choose("these");
    expect($("allow-code")).toBeNull();
  });

  test("all countries: sent with your code", async () => {
    await activityPage({ [ALLOW("e1")]: { body: { status: "allowed", allowance: ANY } } });
    await tap("Allow until");
    choose("any");
    $("allow-code").value = " 123456 ";
    await submitAllow();
    expect(server.sent(ALLOW("e1"))[0].json()).toEqual({ scope: "any", until: "2026-11-26", code: "123456" });
    expect(region("say")).toBe(ALLOWED);
  });

  // the code to go on in the middle (Phase 7a, N19): a step-up's code is not sent again after it (N125)
  const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used "
    + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } };
  async function codeToGoOn() {
    expect($("confirm-dlg").open).toBe(true);
    $("cc").value = "234567";
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect($("confirm-dlg").open).toBe(false);
  }
  test("all countries after the code to go on: not sent again - your code's time was used", async () => {
    await activityPage({ [ALLOW("e1")]: PAUSED, "POST /api/portal/admin/auth/session/confirm": { body: { status: "ok" } } });
    await tap("Allow until");
    choose("any");
    $("allow-code").value = "123456";
    await submitAllow();
    await codeToGoOn();
    expect(server.sent(ALLOW("e1"))).toHaveLength(1);
    expect($("allow-err").textContent).toBe("This network needed your code first, so nothing was changed - type the "
      + "next code your app shows.");
    expect($("allow-code").value).toBe("");
    expect(allowDlg().open).toBe(true);
  });
  test("these countries after the code to go on: sent again", async () => {
    await activityPage({ [ALLOW("e1")]: [PAUSED, { body: { status: "allowed", allowance: LISTED } }],
                         "POST /api/portal/admin/auth/session/confirm": { body: { status: "ok" } } });
    await tap("Allow until");
    await submitAllow();
    await codeToGoOn();
    expect(server.sent(ALLOW("e1"))).toHaveLength(2);
    expect(allowDlg().open).toBe(false);
    expect(region("say")).toBe(ALLOWED);
  });

  test("a wrong code: said at the field, the focus back in it, the field emptied for the next one", async () => {
    await activityPage({ [ALLOW("e1")]: { status: 403, body: { detail: WRONG, code: "wrong_code" } } });
    await tap("Allow until");
    choose("any");
    $("allow-code").value = "111111";
    await submitAllow();
    expect(allowDlg().open).toBe(true);
    expect($("allow-err").textContent).toBe(WRONG);                   // heard there (FX43: not seen twice)
    expect($("allow-code-error").textContent).toBe(WRONG);            // FX43: at the field, as the page's code forms
    expect(document.activeElement).toBe($("allow-code"));
    expect($("allow-code").value).toBe("");
  });

  test("a lock on your codes says until when", async () => {
    await activityPage({ [ALLOW("e1")]: { status: 429, body: { detail: "Too many wrong codes.", code: "locked",
                                                               until: "2026-11-19T09:15:00+00:00" } } });
    await tap("Allow until");
    choose("any");
    $("allow-code").value = "111111";
    await submitAllow();
    expect($("allow-err").textContent).toBe("Too many wrong codes. Try again after 09:15.");
  });

  test.each([
    [403, "Nobody approves their own sign-in - another administrator must."],
    [422, "Pick a date from today to 30 days from now, by your organisation's own days."],
    [503, "PhishAwareness did not answer, so nothing was allowed - it tells your other administrators of a wider "
      + "choice. Try again in a moment."],
  ])("a refusal (%s) is said in the dialog, the focus on it - what was chosen stays", async (status, detail) => {
    await activityPage({ [ALLOW("e1")]: { status, body: { detail } } });
    await tap("Allow until");
    $("allow-note").value = "a note";
    await submitAllow();
    expect(allowDlg().open).toBe(true);
    expect($("allow-err").textContent).toBe(detail);
    expect(document.activeElement).toBe($("allow-err"));
    expect($("allow-note").value).toBe("a note");
  });

  test("gone meanwhile (404): the dialog goes, the list comes again, the sentence is said", async () => {
    await activityPage({ [ALLOW("e1")]: { status: 404, body: { detail: "No such entry waits for your review." } } });
    await tap("Allow until");
    await submitAllow();
    expect(allowDlg().open).toBe(false);
    expect(states()).toEqual(["open", "open"]);
    expect(region("oops")).toBe("No such entry waits for your review.");
  });

  test("Escape is Cancel - not while it is being allowed", async () => {
    const held = deferred();
    await activityPage({ [ALLOW("e1")]: () => held.promise });
    await tap("Allow until");
    expect(pressEscape()).toBe(true);
    expect(allowDlg().open).toBe(false);
    await tap("Allow until");
    allowDlg().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    pressEscape();
    await wait(200);
    expect(allowDlg().open).toBe(true);
    expect($("allow-status").textContent).toBe("Wait a moment - it is being allowed.");
    held.resolve({ body: { status: "allowed", allowance: LISTED } });
    await wait(200);
    expect(allowDlg().open).toBe(false);
  });
});

describe("Remove (N394)", () => {
  async function allowedList(answer) {
    await activityPage({ [REVIEW]: [entries(), entries(entry("e1", { allowances: [LISTED] }))],
                         [REMOVE("a1")]: answer });
    await tap("Allowed");
  }

  test("asks first: whose, what it allows, what removing does - Cancel first", async () => {
    await allowedList({ body: { status: "removed" } });
    const remove = document.querySelector("#rv-list .allowances button");
    remove.focus();
    remove.click();
    await wait(200);
    const d = removeDlg();
    expect(d.open).toBe(true);
    expect($("remove-h").textContent).toBe("Remove this allowance?");
    expect(d.getAttribute("aria-labelledby")).toBe("remove-h");
    expect(d.getAttribute("aria-describedby")).toBe("remove-p remove-points");
    expect(text($("remove-p"))).toBe("ann@example.test Allowed from United States (US) and Canada (CA) until "
      + "the end of 26 November 2026 - by boss2@acme.test.");
    expect([...d.querySelectorAll("li")].map(text)).toEqual([
      "From the next sign-in or request it lets nothing through: from outside the trusted countries, Block stops "
        + "them again.", "They are told by email."]);
    const choices = [...d.querySelectorAll("button")].map((b) => b.textContent.trim());
    expect(choices).toEqual(["Cancel", "Yes, remove it"]);
    expect(document.activeElement).toBe(button("Cancel", d));
    await tap("Cancel", d);
    expect(d.open).toBe(false);
    expect(document.activeElement).toBe(remove);
    expect(server.sent(REMOVE("a1"))).toEqual([]);
  });

  test("Yes, remove it: removed - the list comes again, it is said", async () => {
    await allowedList({ body: { status: "removed" } });
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    await tap("Yes, remove it", removeDlg());
    expect(server.sent(REMOVE("a1"))).toHaveLength(1);
    expect(server.sent(REMOVE("a1"))[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(removeDlg().open).toBe(false);
    expect(states()).toEqual(["open", "allowed", "allowed"]);
    expect(document.activeElement).toBe($("rv-h"));
    expect(region("say")).toBe(REMOVED);
  });

  test("not active any more (404): said once the list is read again", async () => {
    await allowedList({ status: 404, body: { detail: "No such allowance is active." } });
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    await tap("Yes, remove it", removeDlg());
    expect(removeDlg().open).toBe(false);
    expect(states()).toEqual(["open", "allowed", "allowed"]);
    expect(region("oops")).toBe("No such allowance is active.");
  });

  test("another refusal is said in the dialog, the focus on it", async () => {
    await allowedList({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    await tap("Yes, remove it", removeDlg());
    expect(removeDlg().open).toBe(true);
    expect($("remove-err").textContent).toBe("The server is busy - try again in a moment.");
    expect(document.activeElement).toBe($("remove-err"));
  });
});

describe("what the page holds", () => {
  const rule = (selector) => {
    const m = CSS.match(new RegExp(`(^|\\n)${selector.replace(/[.*:[\]()]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
    if (!m) throw new Error(`no rule ${selector}`);
    return m[2];
  };
  test("the two dialogs are never wider than the screen; a choice's box is not a field's width (320 px)", () => {
    server = portalServer();
    expect(rule("#allow-dlg,#remove-dlg")).toMatch(/max-width:\s*min\(480px,\s*calc\(100% - 2em\)\)/);
    expect(rule("#allow-dlg h2,#allow-dlg p,#allow-dlg label,#remove-dlg h2,#remove-dlg p,#remove-dlg li"))
      .toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule("label.check input")).toMatch(/width:\s*auto/);
  });

  test("the country names are the portal's own (app/countries/names.py)", () => {
    server = portalServer();
    const root = join(process.cwd(), "..", "portal", "app");
    const source = readFileSync(join(root, "countries", "names.py"), "utf8");
    const table = source.slice(source.indexOf("NAMES"), source.indexOf("}", source.indexOf("NAMES")));
    const portal = Object.fromEntries([...table.matchAll(/"([A-Z]{2})": "([^"]+)"/g)].map((m) => [m[1], m[2]]));
    expect(Object.keys(portal)).toHaveLength(250);
    const js = SOURCE;                                   // the page's scripts, as index.html loads them
    const block = js.slice(js.indexOf("const COUNTRY_NAMES={"), js.indexOf("};", js.indexOf("const COUNTRY_NAMES={")));
    const page = Object.fromEntries([...block.matchAll(/([A-Z]{2}):("(?:[^"\\]|\\.)*")/g)]
      .map((m) => [m[1], JSON.parse(m[2])]));
    expect(page).toEqual(portal);
  });
});
