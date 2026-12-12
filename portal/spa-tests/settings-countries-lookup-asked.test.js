// FX74, the portal page's half (the re-review's RF3 - FX4): the Settings card promises a lookup answer only where the
// service will be asked. A private network is never asked (lookup._special), yet the card said "The lookup service
// has no answer for it yet." for good - in S4's own case, the portal behind a proxy it does not trust. Now, the words
// of the console's twin (agent C2's N588): a private network - "The lookup service is never asked about a private
// network."; any other address it is never asked about (no address; outside, or unknown, under Alert) - no lookup
// line; "... has no answer for it yet." only where it will be asked (inside the trusted countries, or under Block);
// a remembered answer is said as before.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const LOOKUP = { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo", credit_url: "https://ipinfo.io",
                 service: true };
const card = (mode, address) => ({ mode, countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                                   second_source: true, read_at: "2026-11-19T08:55:00+00:00", gone_since: null,
                                   install_off: false, install_switch_unknown: false, has_data: true, lookup: LOOKUP,
                                   your_address: { second: null, second_name: null, ...address } });
const PRIVATE = { country: "private", name: "a private network" };
const FR = { country: "FR", name: "France (FR)" };
const US = { country: "US", name: "United States (US)" };
const UNKNOWN = { country: "unknown", name: "an unknown country" };
const NONE = { country: null, name: null };
const NEVER = "The lookup service is never asked about a private network.";
const YET = "The lookup service has no answer for it yet.";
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

async function lookupLine(body) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test",
                            pa_tenant_id: "t1", pa_service_token_set: true, onboarding_floor: 25,
                            inperson_after_days: 14 } },
                          "GET /api/portal/admin/sign-in-countries": { body } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...document.querySelectorAll("#view button, #sideNav button")].find((x) => x.textContent.trim() === "Settings");
  b.focus();
  b.click();
  await wait(200);
  // the address's lookup line, the one after "Your address now" - not this portal's own lookup line
  return [...document.querySelectorAll("#sic-body p")].map((p) => p.textContent)
    .filter((t) => t.startsWith("The lookup service"));
}

describe("the lookup line is promised only where the service will be asked (FX74, RF3)", () => {
  test.each([
    ["a private network", "block", PRIVATE, [NEVER]],                     // was: YET, for good
    ["no address", "block", NONE, []],                                     // was: YET
    ["outside, under Alert", "alert", US, []],                             // was: YET
    ["unknown, under Alert", "alert", UNKNOWN, []],                        // was: YET
    ["inside, under Alert", "alert", FR, [YET]],
    ["outside, under Block", "block", US, [YET]],
    ["unknown, under Block", "block", UNKNOWN, [YET]],
    ["a remembered answer for an outside address", "alert", { ...US, second: "DE", second_name: "Germany (DE)" },
     ["The lookup service places it in Germany (DE)."]],
  ])("%s (%s)", async (_, mode, address, said) => {
    expect(await lookupLine(card(mode, address))).toEqual(said);
  });
});
