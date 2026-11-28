// The countries on an employee's own Security page (Phase 7b, step 9 item 2, N410 - the console's N395 for the
// portal's page): each event of "What was noticed" says where its network was - the registries' answer, the
// lookup service's when it differs, the countries that were outside at the two country kinds (in the owner's
// words) - and IPinfo's credit line shows once under the list wherever a lookup answer shows. The server's
// words go in as text only.
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const PAGE = "GET /api/portal/security";
const AT = "2026-11-19T08:15:00+00:00";
const NOW = "19 November 2026 at 08:15";
const US = { code: "US", name: "United States (US)" };
const CA = { code: "CA", name: "Canada (CA)" };
const FR = { code: "FR", name: "France (FR)" };
const UNKNOWN = { code: "unknown", name: "an unknown country" };
const STOPPED = "Stopped: a sign-in from outside the countries your organisation trusts";
const LET_IN = "Signed in from outside the countries your organisation trusts";
const CREDIT = "IP address data is powered by IPinfo";
const HERE = { id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT };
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

const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const event = (kind, country, more = {}) => ({ kind, browser: "Firefox", network: "203.0.113.0/24", at: AT,
                                               count: 1, country, ...more });
const lists = (events) => ({ sessions: [HERE], unfinished: [], devices: [], sign_ins: [], events,
                             wrong_passwords: [] });
const noticed = () => [...document.querySelectorAll("#empbody section")]
  .find((s) => s.querySelector("h4").textContent === "What was noticed");
const items = () => [...noticed().querySelectorAll("li")].map(text);
const credits = () => document.querySelectorAll("#empbody .credit");
// Signed in, on the dashboard; then its Security page with these events.
async function securityPage(events) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [PAGE]: { body: lists(events) } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Security");
  b.focus();
  b.click();
  await wait(200);
}

describe("the two country kinds (N410)", () => {
  test("in the owner's words, with where the network was and what was outside", async () => {
    await securityPage([event("blocked_country", { files: US, lookup: null, outside: [US] }),
                        event("outside_country", { files: UNKNOWN, lookup: null, outside: [UNKNOWN] },
                              { browser: null, network: "192.0.2.0/24", count: 2 })]);
    expect(items()).toEqual([
      `${STOPPED} Firefox, network 203.0.113.0/24. ${NOW}. Where: United States (US). Outside the trusted `
        + "countries: United States (US).",
      `${LET_IN} (2 times) Unknown browser, network 192.0.2.0/24. ${NOW}. Where: an unknown country. Outside `
        + "the trusted countries: an unknown country.",
    ]);
    expect(credits()).toHaveLength(0);                                    // no lookup answer shown
  });

  test("the lookup service's answer, when it differs: both said, and IPinfo's credit line once", async () => {
    const placed = { files: US, lookup: CA, outside: [US, CA] };
    await securityPage([event("blocked_country", placed), event("outside_country", placed)]);
    expect(items()[0]).toBe(`${STOPPED} Firefox, network 203.0.113.0/24. ${NOW}. Where: registered in United `
      + "States (US); the lookup service places it in Canada (CA). Outside the trusted countries: United States "
      + "(US) and Canada (CA).");
    const credit = credits();
    expect(credit).toHaveLength(1);
    expect(noticed().contains(credit[0])).toBe(true);                     // under the list it is about
    expect(text(credit[0])).toBe(CREDIT);
    const link = credit[0].querySelector("a");
    expect([link.textContent, link.getAttribute("href")]).toEqual(["IPinfo", "https://ipinfo.io"]);
  });

  test.each([
    ["agrees", US], ["names no country", { code: "none", name: "no country" }],
  ])("the lookup service %s: the registries' answer alone, no credit line", async (_, lookup) => {
    await securityPage([event("blocked_country", { files: US, lookup, outside: [US] })]);
    expect(items()[0]).toContain(`${NOW}. Where: United States (US). Outside the trusted countries: United `
      + "States (US).");
    expect(items()[0]).not.toContain("lookup service");
    expect(credits()).toHaveLength(0);
  });
});

describe("every other kind", () => {
  test("says where its network is now - no countries outside", async () => {
    await securityPage([event("new_device", { files: FR, lookup: null, outside: [] }),
                        event("wasnt_me", null, { browser: null, network: null })]);
    expect(items()).toEqual([`Signed in from a new device Firefox, network 203.0.113.0/24. ${NOW}. Where: `
                               + "France (FR).",
                             `You said a sign-in wasn't you Unknown browser, unknown network. ${NOW}.`]);
    expect(credits()).toHaveLength(0);
  });

  test("a row without countries (an older server) reads as before", async () => {
    const { country: _, ...old } = event("new_device", null);
    await securityPage([old]);
    expect(items()).toEqual([`Signed in from a new device Firefox, network 203.0.113.0/24. ${NOW}.`]);
  });
});

test("the server's place names are shown as text - never as markup", async () => {
  const evil = { code: "XX", name: "<img src=x onerror=alert(1)>" };
  await securityPage([event("blocked_country", { files: evil, lookup: { code: "YY", name: "<b>bold</b>" },
                                                 outside: [evil] })]);
  expect(document.querySelector("#empbody img")).toBeNull();
  expect([...document.querySelectorAll("#empbody b")].map((b) => b.textContent)).not.toContain("bold");
  expect(items()[0]).toContain("Where: registered in <img src=x onerror=alert(1)>; the lookup service places it "
    + "in <b>bold</b>. Outside the trusted countries: <img src=x onerror=alert(1)>.");
});
