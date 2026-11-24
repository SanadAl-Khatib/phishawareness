// FX64 (the manager's N506 - FX34's card line, N184): the Settings card says when THIS portal has no country data
// while Alert or Block is saved - the check is skipped then, so the saved setting checks nothing on this portal until
// data arrives (the daily summary's line says it; the card did not: it read "Block - a sign-in from outside the
// trusted countries is stopped ..." while nothing was checked). The console's twin says it of its own server's data.
// In the page's alert style and said as an alert - as the card's failed read is (FX41); with Off, or with this
// install's switch off (nothing is checked either way - the switch's own line says why), or with data: no such line.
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
const noData = (label) => `This portal has no country data yet, so the saved ${label} checks nothing on this portal `
  + "until it has some: sign-ins to the portal go on as with Off. Its operator checks the download of the registries' "
  + "file.";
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
async function settingsPage(body) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test",
                            pa_tenant_id: "t1", pa_service_token_set: true, onboarding_floor: 25,
                            inperson_after_days: 14 } },
                          "GET /api/portal/admin/sign-in-countries": { body } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === "Settings");
  b.focus();
  b.click();
  await wait(200);
}
const banners = () => [...$("sic-body").querySelectorAll(".banner.bad")].map(text);

describe("no country data on this portal while Alert or Block is saved (FX64, N506)", () => {
  test.each([["block", "Block"], ["alert", "Alert"]])("%s saved: the card says it checks nothing until data arrives - "
    + "in the alert style, said as an alert", async (mode, label) => {
    await settingsPage({ ...BLOCK, mode, has_data: false });
    expect(banners()).toEqual([noData(label)]);                      // was: nothing
    expect(text($("sic-body").querySelector("p"))).toBe(noData(label));  // first in the card
    expect(region("oops")).toBe(noData(label));
  });

  test.each([
    ["Off", { mode: "off", countries: [], has_data: false }],
    ["this install's switch off", { install_off: true, has_data: false }],
    ["data here", { has_data: true }],
    ["an answer that does not say it", {}],
  ])("%s: no such line", async (_, more) => {
    await settingsPage({ ...BLOCK, ...more });
    expect(banners()).toEqual([]);
    expect(region("oops")).toBe("");
  });
});
