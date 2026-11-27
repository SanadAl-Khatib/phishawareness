// FX47, the portal page's half (Phase 7b's React review R3, N464 - FX29's rule): the Settings card checks the shape
// of the setting's answer before it draws it. Any answer was drawn: a proxy's sign-in page served 200, or an empty
// answer, read as "Off - no sign-in to the portal is checked by country." and "Not read from PhishAwareness yet" -
// while the portal enforces its kept copy; countries that were not a list left the card on "Loading..." for good.
// Now an answer that is not an object with one of the three modes and a list of countries - or one that cannot be
// drawn - is said as a failed read (FX41's alert): "Could not load the sign-in countries: The portal sent an answer
// this page cannot read."
import { loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const BLOCK = { mode: "block", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                second_source: false, read_at: "2026-11-19T08:55:00+00:00", gone_since: null, install_off: false,
                install_switch_unknown: false,
                lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                          credit_url: "https://ipinfo.io", service: false },
                your_address: { country: "FR", name: "France (FR)", second: null, second_name: null } };
const UNREADABLE = "Could not load the sign-in countries: The portal sent an answer this page cannot read.";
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
async function settingsPage(answer) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test",
                            pa_tenant_id: "t1", pa_service_token_set: true, onboarding_floor: 25,
                            inperson_after_days: 14 } },
                          "GET /api/portal/admin/sign-in-countries": answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === "Settings");
  b.focus();
  b.click();
  await wait(200);
}

describe("an answer of the wrong shape is no setting (FX47, R3)", () => {
  test.each([
    ["a page that is not the portal's (a proxy's sign-in page, served 200)", { body: "<html>Sign in</html>" }],
    ["an empty answer", { body: {} }],
    ["no answer body at all", { body: null }],
    ["a mode it does not know", { body: { ...BLOCK, mode: "sometimes" } }],
    ["a mode that is a name of every object's", { body: { ...BLOCK, mode: "constructor" } }],
    ["countries that are not a list", { body: { ...BLOCK, countries: "FR" } }],
    ["no countries", { body: { ...BLOCK, countries: null } }],
    ["a country that cannot be read", { body: { ...BLOCK, countries: [null] } }],
  ])("%s: said as a failed read - never as Off, never Loading for good", async (_, answer) => {
    await settingsPage(answer);
    const card = $("sic-body");
    expect(text(card.querySelector("p"))).toBe(UNREADABLE);
    expect(card.querySelectorAll("p")).toHaveLength(1);
    expect(region("oops")).toBe(UNREADABLE);
    expect([...card.querySelectorAll("button")].map(text)).toEqual(["Try again"]);
  });

  test("an answer of the right shape is drawn as before", async () => {
    await settingsPage({ body: BLOCK });
    expect(text($("sic-body").querySelector("p"))).toBe("Block - a sign-in from outside the trusted countries is "
      + "stopped until an administrator allows it, and so is a session used from outside them; the employee and "
      + "the administrators are told.");   // (FX135; F1 point 4)
    expect(region("oops")).toBe("");
  });
});
