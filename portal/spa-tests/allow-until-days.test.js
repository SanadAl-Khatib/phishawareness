// FX34's W4 and W6 on the portal's page (Phase 7b's browser check; N469, the React review's Q2): "Allow until"
// counts the organisation's own days - as the server does (routes_admin.activity_allow: trusted_countries.today
// and end_of) - by the organisation's time zone, which the review list now says:
// - W6: the date field offers only the days the server takes - from the organisation's today to 30 days on (it
//   had no min / max: the picker offered any date and only the server's sentence stopped a wrong one), a week on
//   to start; a day typed outside them is said at the field in the server's own words, and nothing is sent;
// - W4: an allowance reads "until the end of 28 November 2026" - the day the dialog and the emails name - not the
//   next midnight in the viewer's time ("until 29 November 2026 at 00:00" read as another day).
// The viewer's own time zone counts for nothing in either; none named, or one the browser does not know: UTC, as
// the server (trusted_countries._zone).
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const REVIEW = "GET /api/portal/admin/activity/review";
const ALLOW = (id) => `POST /api/portal/admin/activity/review/${id}/allow`;
const REMOVE = (id) => `POST /api/portal/admin/activity/review/allowances/${id}/remove`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const FR = { code: "FR", name: "France (FR)" };
// the server's words for a day out of range (routes_admin.BAD_DATE)
const BAD_DATE = "Pick a date from today to 30 days from now, by your organisation's own days.";
const entry = (extra = {}) => ({ id: "e1", account: "ann@example.test", kind: "blocked_country", high: true,
                                 browser: "Firefox", network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00",
                                 count: 1, reviewed_at: null, reviewed_by: null, note: null,
                                 country: { files: FR, lookup: null, outside: [FR] }, allowances: [], ...extra });
const ALLOWED = { body: { status: "allowed", allowance: { id: "a9", scope: "listed", countries: ["FR"],
                                                         until: "2026-11-27T15:00:00+00:00",
                                                         granted_by: "boss@acme.test" } } };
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
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// The Activity page of an organisation administrator; the review list's answer says `zone`.
async function activityPage(zone, entries = [entry()], routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          [REVIEW]: { body: { entries, time_zone: zone } }, [ALLOW("e1")]: ALLOWED, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
}
// a calendar day `n` days on
const plus = (day, n) => new Date(Date.parse(`${day}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
function submitAllow() {
  $("allow-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

describe("the date field counts the organisation's days (W6, N469)", () => {
  test.each([
    // [what, the organisation's zone, the viewer's zone, now, the organisation's today]
    ["east of the viewer", "Asia/Tokyo", "UTC", "2026-11-19T20:00:00Z", "2026-11-20"],
    ["west of the viewer", "America/Los_Angeles", "UTC", "2026-11-19T05:00:00Z", "2026-11-18"],
    ["UTC, the viewer far east", "UTC", "Pacific/Kiritimati", "2026-11-19T12:00:00Z", "2026-11-19"],
    ["none named: UTC", null, "Asia/Tokyo", "2026-11-19T20:00:00Z", "2026-11-19"],
    ["one this browser does not know: UTC", "Mars/Olympus_Mons", "Asia/Tokyo", "2026-11-19T20:00:00Z", "2026-11-19"],
  ])("%s: from its today to 30 days on, a week on to start", async (_, zone, viewer, now, today) => {
    process.env.TZ = viewer;
    vi.setSystemTime(Date.parse(now));
    await activityPage(zone);
    await tap("Allow until");
    const f = $("allow-date");
    expect([f.min, f.max, f.value]).toEqual([today, plus(today, 30), plus(today, 7)]);
    await submitAllow();
    expect(server.sent(ALLOW("e1")).map((r) => r.json().until)).toEqual([plus(today, 7)]);
  });

  test.each([["the day before its today", -1, false], ["its today", 0, true], ["30 days on", 30, true],
             ["31 days on", 31, false]])("%s: %s", async (_, n, sent) => {
    vi.setSystemTime(Date.parse("2026-11-19T20:00:00Z"));       // the 20th in Tokyo
    await activityPage("Asia/Tokyo");
    await tap("Allow until");
    const f = $("allow-date");
    f.value = plus("2026-11-20", n);
    await submitAllow();
    expect(server.sent(ALLOW("e1")).map((r) => r.json().until)).toEqual(sent ? [f.value] : []);
    if (sent) return;
    // said at the field in the server's own words - not "Check this field." - and nothing was sent
    expect($("allow-date-error").textContent).toBe(BAD_DATE);
    expect(f.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(f);
    expect($("allow-dlg").open).toBe(true);
  });
});

describe("an allowance lasts to the end of the organisation's day - said so (W4)", () => {
  // Amman is UTC+3: the end of 28 November there is 21:00 UTC on the 28th
  const listed = { id: "a1", scope: "listed", countries: ["FR", "DE"], until: "2026-11-28T21:00:00+00:00",
                   granted_by: "boss2@acme.test" };
  const any = { id: "a2", scope: "any", countries: null, until: "2026-11-28T21:00:00+00:00",
                granted_by: "boss2@acme.test" };
  test.each([["UTC"], ["Asia/Tokyo"], ["America/Los_Angeles"], ["Pacific/Kiritimati"]])("the viewer in %s: the "
    + "Allowed list and Remove's "
    + "question name the day it ends", async (viewer) => {
    process.env.TZ = viewer;
    await activityPage("Asia/Amman", [entry({ allowances: [listed, any] })],
                       { [REMOVE("a1")]: { body: { status: "removed" } } });
    await tap("Allowed");
    const said = [...document.querySelectorAll("#rv-list .allowances li span")].map(text);
    expect(said).toEqual([
      "Allowed from France (FR) and Germany (DE) until the end of 28 November 2026 - by boss2@acme.test.",
      "Allowed from any country until the end of 28 November 2026 - by boss2@acme.test."]);
    document.querySelector("#rv-list .allowances button").click();
    await wait(200);
    expect(text($("remove-p"))).toBe("ann@example.test Allowed from France (FR) and Germany (DE) until the end of "
      + "28 November 2026 - by boss2@acme.test.");
  });

  test("no time zone named: the end of the day in UTC, as the server counts it", async () => {
    process.env.TZ = "Asia/Tokyo";
    await activityPage(null, [entry({ allowances: [{ ...listed, until: "2026-11-29T00:00:00+00:00" }] })]);
    await tap("Allowed");
    expect(text(document.querySelector("#rv-list .allowances li span")))
      .toBe("Allowed from France (FR) and Germany (DE) until the end of 28 November 2026 - by boss2@acme.test.");
  });
});
