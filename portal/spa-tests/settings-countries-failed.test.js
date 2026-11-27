// FX41 (Phase 7b's a11y review A6, N458 - WCAG 4.1.3): the Settings card says a failed read of the sign-in countries
// as the page's other failed reads do (the Security page's secFailed): the card loads after the page has taken the
// focus, and its failure was drawn as muted text with no role - a screen reader heard nothing, and later it read as
// one of the card's facts. Now it is said in the page's alert line, shown in the card - not muted - with "Try
// again": the focus to the card's heading, what was said of the failure goes, then the read again.
import { NETWORK, deferred, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const SETTINGS = "GET /api/portal/admin/settings";
const COUNTRIES = "GET /api/portal/admin/sign-in-countries";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const CONNECTION = { pa_base_url: "https://pa.acme.test", pa_tenant_id: "t1", pa_service_token_set: true,
                     onboarding_floor: 25, inperson_after_days: 14 };
const BLOCK = { mode: "block", countries: [{ code: "FR", name: "France (FR)" }], time_zone: "Europe/Paris",
                second_source: false, read_at: "2026-11-19T08:55:00+00:00", gone_since: null, install_off: false,
                install_switch_unknown: false,
                lookup: { provider: "IPinfo Lite", credit: "IP address data is powered by IPinfo",
                          credit_url: "https://ipinfo.io", service: false },
                your_address: { country: "FR", name: "France (FR)", second: null, second_name: null } };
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
const card = () => $("sic-body");
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function settingsPage(answers) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          [SETTINGS]: { body: CONNECTION }, [COUNTRIES]: answers });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Settings");
}

describe("a failed read of the Settings card's sign-in countries (FX41, A6)", () => {
  test.each([
    ["a refusal", BUSY, "The server is busy - try again in a moment."],
    ["no answer", NETWORK, "The portal did not answer."],
  ])("%s: said in the alert line, shown in the card - not muted -, with Try again", async (_, answer, why) => {
    await settingsPage([answer]);
    const said = `Could not load the sign-in countries: ${why}`;
    expect(region("oops")).toBe(said);                              // was: nothing said
    const p = card().querySelector("p");
    expect(text(p)).toBe(said);
    expect(p.classList.contains("muted")).toBe(false);              // not one of the card's facts
    expect([...card().querySelectorAll("button")].map(text)).toEqual(["Try again"]);
  });

  test("Try again: the focus to the card's heading, the old failure goes, then the read again", async () => {
    const held = deferred();
    await settingsPage([BUSY, () => held.promise]);
    await tap("Try again", card());
    const h = $("sic").querySelector("h2");
    expect(document.activeElement).toBe(h);
    expect(h.textContent).toBe("Sign-in countries");
    expect(region("oops")).toBe("");                                 // the failure said before is over
    expect(server.sent(COUNTRIES)).toHaveLength(2);
    held.resolve({ body: BLOCK });
    await wait(200);
    expect(text(card().querySelector("p"))).toBe("Block - a sign-in from outside the trusted countries is stopped "
      + "until an administrator allows it, and so is a session used from outside them; the employee and the "
      + "administrators are told.");     // (FX135; F1 point 4)
    expect(region("oops")).toBe("");
  });

  test("a page left meanwhile: its failure is said nowhere", async () => {
    const held = deferred();
    await settingsPage([() => held.promise]);
    await tap("Overview");
    held.resolve(BUSY);
    await wait(200);
    expect(region("oops")).toBe("");
    expect(card()).toBeNull();
  });
});
