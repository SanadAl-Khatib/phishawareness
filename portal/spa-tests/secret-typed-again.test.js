// What the server says of the portal's two stored secrets, and the page did not (design call N3834): the ticketing
// header's value or the service token cannot be read any more (another PORTAL_ENCRYPTION_KEY), or the header's value
// was deleted with a save, because the webhook's address is another server. Each is said where the administrator types
// it, with what to do - and what is left to do after a save stays in the status line, never a toast alone.
import { buttonsIn, deferred, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const CONFIG = { enabled: true, webhook_url: "https://hook.acme.test/x", auth_header_name: "Authorization",
                 auth_header_set: true, auth_header_unreadable: false, system_label: "Jira" };
const SETTINGS = { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                   pa_service_token_unreadable: false, onboarding_floor: 35, inperson_after_days: 30 };
const PUT = "PUT /api/portal/admin/ticket-config";
const DROPPED = "Ticketing saved, but the auth header value was deleted, because the address is another server - type the "
  + "value again and press Save.";
// (as the server says it in the ticket log and the sync's log: ticket.HEADER_UNREADABLE, pa_client.TOKEN_UNREADABLE)
const HEADER = "The stored value cannot be read (PORTAL_ENCRYPTION_KEY may have changed since it was saved), so no ticket "
  + "can carry it - type it again and press Save, or have the old key put back.";
const TOKEN = "The stored token cannot be read (PORTAL_ENCRYPTION_KEY may have changed since it was saved), so the sync can "
  + "ask about nobody - paste it again with your code and press Save connection, or have the old key put back.";
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
async function press(words) {
  const b = buttonsIn($("view")).find((x) => x.textContent.trim() === words);
  b.focus();
  b.click();
  await wait(200);
}
async function open(name, routes = {}) {
  server = portalServer({
    "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" }),
    "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                                pending_escalations: [] } },
    "GET /api/portal/admin/ticket-config": { body: CONFIG }, "GET /api/portal/admin/tickets": { body: [] },
    "GET /api/portal/admin/settings": { body: SETTINGS },
    "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [], time_zone: null, second_source: false,
      read_at: null, install_off: false, lookup: { provider: "IPinfo Lite", service: false } } }, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await press(name);
}
// a field, its label's words and what describes it
const field = (id) => [document.querySelector(`label[for="${id}"]`).textContent.trim(),
                       $($(id).getAttribute("aria-describedby")).textContent];

describe("a stored secret this server cannot read any more", () => {
  test.each([
    ["Ticketing", "tHVal", "GET /api/portal/admin/ticket-config",
      { ...CONFIG, auth_header_set: false, auth_header_unreadable: true }, "Auth header value", HEADER],
    ["Settings", "sToken", "GET /api/portal/admin/settings",
      { ...SETTINGS, pa_service_token_set: false, pa_service_token_unreadable: true }, "Service token", TOKEN],
  ])("%s: said at its field, with what to do", async (page, id, read, body, label, words) => {
    await open(page, { [read]: { body } });
    expect(field(id)).toEqual([label, words]);
  });

  test.each([["Ticketing", "tHVal", "Auth header value (set - leave blank to keep)"],
             ["Settings", "sToken", "Service token (set - blank keeps it)"]])(
    "%s: nothing is said of one it can read", async (page, id, label) => {
      await open(page);
      expect(field(id)).toEqual([label, ""]);
    });
});

describe("a save that deleted the header's value", () => {
  const after = { ...CONFIG, webhook_url: "https://other.test/x", auth_header_set: false };

  test("said in the status line, which stays - the field empty and no longer 'set'", async () => {
    await open("Ticketing", { "GET /api/portal/admin/ticket-config": [{ body: CONFIG }, { body: after }],
                              [PUT]: { body: { ...after, auth_header_dropped: true } } });
    $("tUrl").value = "https://other.test/x";
    await press("Save");
    expect([region("say"), region("toast")]).toEqual([DROPPED, ""]);
    expect(field("tHVal")[0]).toBe("Auth header value");
    await wait(60_000);
    expect(region("say")).toBe(DROPPED);
  });

  test("its page left before the answer came: said on the page shown", async () => {
    const held = deferred();
    await open("Ticketing", { [PUT]: () => held.promise });
    await press("Save");
    await press("Settings");
    held.resolve({ body: { ...after, auth_header_dropped: true } });
    await wait(200);
    expect(document.querySelector("#admbody h1").textContent).toBe("Settings");
    expect([region("say"), region("toast")]).toEqual([DROPPED, ""]);
  });

  test("any other save: 'Ticketing saved.' as before, a toast", async () => {
    await open("Ticketing", { [PUT]: { body: { ...CONFIG, auth_header_dropped: false } } });
    await press("Save");
    expect(region("say")).toBe("");
    expect(region("toast")).toContain("Ticketing saved.");
  });
});
