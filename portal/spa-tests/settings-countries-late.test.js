// FX13 (chat 44's open note O3; N421's residual): an answer for the Settings card's sign-in countries that comes
// after that sign-in has ended lands nowhere - not even in the card of the sign-in after it, drawn meanwhile (its
// box is there again; a page left - no box - is pinned in settings-countries.test.js). Whatever it is - the
// setting, or a failure - the new sign-in's card says only its own. Two layers hold it: the administrator pages'
// FX37 guard (App.only - an answer is dropped once the page's sign-in counter has moved) and the card's own
// mine() check after it.
import { deferred, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const SETTINGS = "GET /api/portal/admin/settings";
const COUNTRIES = "GET /api/portal/admin/sign-in-countries";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const A = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const B = { id: "pa-2", email: "boss2@acme.test", role: "org_admin", tenant_id: "t1" };
const CONNECTION = { pa_base_url: "https://pa.acme.test", pa_tenant_id: "t1", pa_service_token_set: true,
                     onboarding_floor: 25, inperson_after_days: 14 };
const LOOKUP = { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                 credit_url: "https://ipinfo.io", service: false };
const setting = (mode, code, name) => ({ body: {
  mode, countries: [{ code, name }], time_zone: "Europe/Paris", second_source: false,
  read_at: "2026-11-19T08:55:00+00:00", gone_since: null, install_off: false, install_switch_unknown: false,
  lookup: LOOKUP, your_address: { country: code, name, second: null, second_name: null } } });
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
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
async function openSettings() {
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === "Settings");
  b.focus();
  b.click();
  await wait(200);
}

describe("a late answer for the sign-in countries of a sign-in that has ended (FX13, O3)", () => {
  test.each([
    ["its setting", setting("block", "DE", "Germany (DE)")],
    ["its failure", BUSY],
  ])("%s is not drawn in the next sign-in's card", async (_, late) => {
    const held = deferred();
    server = portalServer({ [ADM_SESSION]: [session(A)(), session(A)(), session(B)(), session(B)()],
                            "GET /api/portal/admin/overview": OVERVIEW, [SETTINGS]: { body: CONNECTION },
                            [COUNTRIES]: [() => held.promise, setting("alert", "FR", "France (FR)")],
                            "POST /api/portal/admin/auth/logout": { status: 204 } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    await openSettings();                                         // A's card: its answer is on its way
    expect(lines()).toEqual(["Loading..."]);
    $("logoutBtn").click();                                       // A signs out ...
    await wait(200);
    page.App.enter("admin");                                      // ... B is the one signed in now
    await wait(200);
    await openSettings();
    const mine = lines();
    expect(mine[0]).toBe("Alert - a sign-in from outside the trusted countries goes on; the employee and the "
      + "administrators are told.");
    expect(mine[1]).toBe("Trusted countries: France (FR).");
    held.resolve(late);                                           // A's answer, at last
    await wait(200);
    expect(lines()).toEqual(mine);
    expect($("who").textContent).toBe("boss2@acme.test");
  });
});
