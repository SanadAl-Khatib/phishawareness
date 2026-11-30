// Phase 8, the re-review's Y3 and the manager's N1012: since RP4b the two tests' results stay in the page's message
// line - and a failure stayed there as "Test failed: timeout" or "Failed: no answer", naming no test: on Settings it
// sat far from the button among three actions (Save connection, Test connection, Save policy), and an answer that came
// once the page was left stayed on the page chosen - on Employees - saying nothing of where it came from. Now each
// failure names its test: "Test ticket failed: <reason>", "Connection test failed: <error>" - on the test's own page
// and on a page left alike. The successes keep their words ("Test ticket sent.", "Connected (12 employees).").
import { deferred, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                   auth_header_name: "", auth_header_set: false,
                                                   system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1",
                                              pa_service_token_set: true, onboarding_floor: 25,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [], time_zone: null,
                                                       second_source: false, read_at: null, install_off: false,
                                                       lookup: { provider: "IPinfo Lite", service: false } } },
};
const TICKET = "POST /api/portal/admin/ticket-config/test";
const CONNECTION = "POST /api/portal/admin/settings/test";
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const tap = async (name, root) => {
  const b = [...(root || document).querySelectorAll("button")].find((x) => x.textContent.trim() === name);
  if (!b) throw new Error(`no button "${name}"`);
  b.focus();
  b.click();
  await wait(200);
};
const rail = (name) => tap(name, $("sideNav"));
async function admin(routes) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}

describe("a test's failure names its test (Y3)", () => {
  test.each([
    ["Send test ticket", "Ticketing", TICKET, { ok: false, reason: "timeout" }, "Test ticket failed: timeout"],
    ["Send test ticket", "Ticketing", TICKET, { ok: false, status_code: 502 }, "Test ticket failed: 502"],
    ["Test connection", "Settings", CONNECTION, { ok: false, error: "no answer" }, "Connection test failed: no answer"],
    ["Test connection", "Settings", CONNECTION, { ok: false }, "Connection test failed: error"],
  ])("%s on its own page: \"%s\"", async (button, page, key, body, words) => {
    await admin({ [key]: { body } });
    await rail(page);
    await tap(button, $("view"));
    await wait(200);
    expect([region("oops"), region("say")]).toEqual([words, ""]);
  });

  test.each([
    ["Send test ticket", "Ticketing", TICKET, { ok: false, reason: "timeout" }, "Test ticket failed: timeout"],
    ["Test connection", "Settings", CONNECTION, { ok: false, error: "no answer" }, "Connection test failed: no answer"],
  ])("%s answered once the page was left: the same words, on the page chosen", async (button, page, key, body, words) => {
    const held = deferred();
    await admin({ [key]: () => held.promise });
    await rail(page);
    await tap(button, $("view"));
    await rail("Employees");
    held.resolve({ body });
    await wait(400);
    expect($("view").querySelector("h1").textContent).toBe("Employees");
    expect(region("oops")).toBe(words);
  });

  test.each([
    ["Send test ticket", "Ticketing", TICKET, { ok: true }, "Test ticket sent."],
    ["Test connection", "Settings", CONNECTION, { ok: true, employees: 12 }, "Connected (12 employees)."],
  ])("%s that works says what it said before", async (button, page, key, body, words) => {
    await admin({ [key]: { body } });
    await rail(page);
    await tap(button, $("view"));
    await wait(200);
    expect([region("say"), region("oops")]).toEqual([words, ""]);
  });
});
