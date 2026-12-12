// FX77 (the re-review's Q2 - FX5, S5, N426; the manager's yes): while the portal goes on with its copy after
// PhishAwareness's own 404 (the first day), the Settings card says until when, and that its check turns Off then. It
// said "Block - ..." and "PhishAwareness has no such setting (HTTP 404) since ..." and nothing of what follows. Not
// once the copy is Off, nor after that time (the next upkeep run drops it), nor without such a 404.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const card = (more) => ({ mode: "block", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                          second_source: false, read_at: "2026-11-19T08:55:00+00:00",
                          gone_since: "2026-11-19T08:58:00+00:00", gone_until: "2026-11-20T08:58:00+00:00",
                          install_off: false, install_switch_unknown: false, has_data: true,
                          lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                                    credit_url: "https://ipinfo.io", service: false },
                          your_address: { country: "FR", name: "France (FR)", second: null, second_name: null },
                          ...more });
const GONE = "PhishAwareness has no such setting (HTTP 404) since 19 November 2026 at 08:58.";
const UNTIL = "The portal goes on with the copy it read last until 20 November 2026 at 08:58 - then its check turns Off.";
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

async function lines(body) {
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
  return [...document.querySelectorAll("#sic-body p")].map((p) => p.textContent);
}

describe("after PhishAwareness's own 404 the card says until when the copy stays (FX77, Q2)", () => {
  test("the copy still checks: until when, and that the check turns Off then - right after the 404's line", async () => {
    const all = await lines(card({}));
    expect(all.slice(all.indexOf(GONE), all.indexOf(GONE) + 2)).toEqual([GONE, UNTIL]);   // was: GONE alone
  });

  test.each([
    ["the copy Off already", { mode: "off", countries: [] }],
    ["after that time", { gone_until: "2026-11-19T08:59:00+00:00" }],
    ["no such 404", { gone_since: null, gone_until: null }],
    ["an answer that does not say until when", { gone_until: undefined }],
  ])("%s: no such line", async (_, more) => {
    expect((await lines(card(more))).filter((t) => t.startsWith("The portal goes on with the copy"))).toEqual([]);
  });
});
