// FX75 (the re-review's RF4 + RF5 - FX4, N495): the card's lookup line for the viewer's address follows sicLookup's
// own rule - the setting on (Alert or Block), this install's switch on, ticked, and a service here. With the switch
// off the address still said the lookup's answer while the next lines said nothing is checked (RF4); and "the
// setting on" was pinned by no test (RF5's mutant lived). All three conditions and the switch are pinned here (the
// tick and the service in settings-countries.test.js).
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const card = (more) => ({ mode: "block", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                          second_source: true, read_at: "2026-11-19T08:55:00+00:00", gone_since: null,
                          install_off: false, install_switch_unknown: false, has_data: true,
                          lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                                    credit_url: "https://ipinfo.io", service: true },
                          your_address: { country: "FR", name: "France (FR)", second: "DE", second_name: "Germany (DE)" },
                          ...more });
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

async function lookupLines(body) {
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
  return [...document.querySelectorAll("#sic-body p")].map((p) => p.textContent)
    .filter((t) => t.startsWith("The lookup service"));
}

describe("the address's lookup line follows sicLookup's own rule (FX75, RF4 + RF5)", () => {
  test.each([
    ["on, the switch on, ticked, a service", {}, ["The lookup service places it in Germany (DE)."]],
    ["this install's switch off", { install_off: true }, []],                  // was: the answer said (RF4)
    ["Off", { mode: "off", countries: [] }, []],                               // RF5: pinned now
  ])("%s", async (_, more, said) => {
    expect(await lookupLines(card(more))).toEqual(said);
  });
});
