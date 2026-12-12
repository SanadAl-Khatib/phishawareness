// The portal's copy of the trusted countries on its administrators' Settings page (Phase 7b, step 9 item 4,
// N411): read-only - the mode and the countries as the portal last read them from PhishAwareness, the time
// zone, when it was read, where the setting is changed, this install's switch, and whether this portal has a
// lookup service of its own (with IPinfo's credit line when it has). It loads on its own: a failure is said in
// its card and the rest of Settings stays. The server's words go in as text only.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const SETTINGS = "GET /api/portal/admin/settings";
const COUNTRIES = "GET /api/portal/admin/sign-in-countries";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const CONNECTION = { pa_base_url: "https://pa.acme.test", pa_tenant_id: "t1", pa_service_token_set: true,
                     onboarding_floor: 25, inperson_after_days: 14 };
const LOOKUP = { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                 credit_url: "https://ipinfo.io", service: false };
const BLOCK = { mode: "block", countries: [{ code: "FR", name: "France (FR)" }, { code: "DE", name: "Germany (DE)" }],
                time_zone: "Europe/Paris", second_source: false, read_at: "2026-11-19T08:55:00+00:00",
                gone_since: null, install_off: false, install_switch_unknown: false, lookup: LOOKUP,
                your_address: { country: "FR", name: "France (FR)", second: null, second_name: null } };
const ADDRESS = "Your address now, as this portal sees it: France (FR).";
const WHERE = "Set in PhishAwareness under Manage, then Settings - the portal follows a change within 5 minutes.";
const CREDIT = "IP address data is powered by IPinfo";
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
const lines = () => [...$("sic-body").querySelectorAll("p")].map(text);
// An organisation administrator on the Settings page.
async function settingsPage(answer = { body: BLOCK }) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          [SETTINGS]: { body: CONNECTION }, [COUNTRIES]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Settings");
  b.focus();
  b.click();
  await wait(200);
}

describe("the portal's copy of the setting (N411)", () => {
  test("Block: the countries, the time zone, when it was read - and where it is changed", async () => {
    await settingsPage();
    expect(text($("sic").querySelector("h2"))).toBe("Sign-in countries");
    expect(lines()).toEqual([
      "Block - a sign-in from outside the trusted countries is stopped until an administrator allows it, and so "
        + "is a session used from outside them; the employee and the administrators are told.",   // (FX135; F1 point 4)
      "Trusted countries: France (FR) and Germany (DE).",
      "Time zone: Europe/Paris.",
      "Read from PhishAwareness 19 November 2026 at 08:55.",
      WHERE,
      ADDRESS,
      "This portal has no lookup service of its own.",
    ]);
    expect($("sic").querySelector(".credit")).toBeNull();
    expect($("sic").querySelectorAll("input, select, textarea, button")).toHaveLength(0);       // read-only
  });

  test("Alert: its own words", async () => {
    await settingsPage({ body: { ...BLOCK, mode: "alert", countries: [{ code: "FR", name: "France (FR)" }] } });
    expect(lines().slice(0, 2)).toEqual([
      "Alert - a sign-in from outside the trusted countries goes on; the employee and the administrators are told.",
      "Trusted countries: France (FR).",
    ]);
  });

  test("PhishAwareness's own 404 is said with since when, apart from the mode (S5, N426)", async () => {
    await settingsPage({ body: { ...BLOCK, gone_since: "2026-11-19T08:58:00+00:00" } });
    expect(lines().slice(0, 6)).toEqual([
      "Block - a sign-in from outside the trusted countries is stopped until an administrator allows it, and so "
        + "is a session used from outside them; the employee and the administrators are told.",   // (FX135; F1 point 4)
      "Trusted countries: France (FR) and Germany (DE).",
      "Time zone: Europe/Paris.",
      "Read from PhishAwareness 19 November 2026 at 08:55.",
      "PhishAwareness has no such setting (HTTP 404) since 19 November 2026 at 08:58.",
      WHERE,
    ]);
  });

  test("never read: Off, and said", async () => {
    await settingsPage({ body: { ...BLOCK, mode: "off", countries: [], time_zone: null, read_at: null } });
    expect(lines()).toEqual([
      "Off - no sign-in to the portal is checked by country.",
      "Not read from PhishAwareness yet - until it is, the portal checks no sign-in by country.",
      WHERE,
      ADDRESS,
      "This portal has no lookup service of its own.",
    ]);
  });

  test("this install's own switch off is said - and no second check is promised or missed", async () => {
    await settingsPage({ body: { ...BLOCK, install_off: true, second_source: true } });
    expect(lines().slice(-2)).toEqual([
      "This portal's own switch (PORTAL_SIGN_IN_COUNTRIES) is off: it checks no sign-in by country, whatever the "
        + "setting says.",
      "This portal has no lookup service of its own.",
    ]);
  });

  test("a value this install's own switch does not know is said - it is taken as on (F6, N436)", async () => {
    await settingsPage({ body: { ...BLOCK, install_switch_unknown: true } });
    expect(lines().slice(-2)).toEqual([
      "This portal's own switch (PORTAL_SIGN_IN_COUNTRIES) has a value it does not know, so it is taken as on: the "
        + "portal checks sign-ins as the setting says. Its operator sets it to on or off.",
      "This portal has no lookup service of its own.",
    ]);
  });

  test.each([
    [true, true, "This portal has its own lookup service (IPinfo Lite): a sign-in's network is checked with the "
      + "registry files and the lookup service.", true],
    [true, false, "This portal has its own lookup service (IPinfo Lite), but the setting does not use it: the "
      + "registry files only.", true],
    [false, true, "This portal has no lookup service of its own: the setting's second check is not made here - "
      + "the registry files only.", false],
  ])("a lookup service %s, ticked %s: said - with IPinfo's credit line when it has one", async (service, ticked,
                                                                                               said, credit) => {
    await settingsPage({ body: { ...BLOCK, second_source: ticked, lookup: { ...LOOKUP, service } } });
    expect(lines()).toContain(said);
    const line = $("sic").querySelector(".credit");
    expect(!!line).toBe(credit);
    if (credit) {
      expect(text(line)).toBe(CREDIT);
      expect([line.querySelector("a").textContent, line.querySelector("a").getAttribute("href")])
        .toEqual(["IPinfo", "https://ipinfo.io"]);
    }
  });

  test("Off with a service: only that it has one", async () => {
    await settingsPage({ body: { ...BLOCK, mode: "off", countries: [], lookup: { ...LOOKUP, service: true } } });
    expect(lines()).toContain("This portal has its own lookup service (IPinfo Lite).");
  });

  const DE_TOO = { country: "FR", name: "France (FR)", second: "DE", second_name: "Germany (DE)" };
  test.each([
    [{ country: "private", name: "a private network", second: null, second_name: null }, false, false,
     ["Your address now, as this portal sees it: a private network.",
      "If you are not on the portal's own network, this portal may not see real addresses - its operator checks "
        + "FORWARDED_ALLOW_IPS."]],
    [{ country: null, name: null, second: null, second_name: null }, false, false,
     ["Your address now, as this portal sees it: not known."]],
    [DE_TOO, true, true, [ADDRESS, "The lookup service places it in Germany (DE)."]],
    [{ country: "FR", name: "France (FR)", second: "none", second_name: null }, true, true,
     [ADDRESS, "The lookup service names no country for it."]],
    [{ country: "FR", name: "France (FR)", second: null, second_name: null }, true, true,
     [ADDRESS, "The lookup service has no answer for it yet."]],
    [DE_TOO, true, false, [ADDRESS]],
    [DE_TOO, false, true, [ADDRESS]],
  ])("the viewer's address as this portal sees it (S4, N425): %j, ticked %s, a service here %s", async (address,
                                                                                    ticked, service, said) => {
    await settingsPage({ body: { ...BLOCK, second_source: ticked, lookup: { ...LOOKUP, service },
                                 your_address: address } });
    const all = lines(), at = all.indexOf(WHERE);
    expect(all.slice(at + 1, at + 1 + said.length)).toEqual(said);
    expect(all[at + 1 + said.length]).toMatch(/^This portal has /);                // the lookup's line follows
  });

  test("a load that fails says why in its card - the rest of Settings stays", async () => {
    await settingsPage({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    expect(lines()).toEqual(["Could not load the sign-in countries: The server is busy - try again in a moment."]);
    expect([...document.querySelectorAll("#admbody h2")].map(text))
      .toEqual(["PhishAwareness connection", "Escalation policy", "Sign-in countries"]);
  });

  test("the server's words are shown as text - never as markup", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    await settingsPage({ body: { ...BLOCK, countries: [{ code: "XX", name: evil }], time_zone: evil,
                                 lookup: { ...LOOKUP, service: true, provider: evil } } });
    expect(document.querySelector("#sic img")).toBeNull();
    expect(lines()).toContain(`Trusted countries: ${evil}.`);
  });
});
