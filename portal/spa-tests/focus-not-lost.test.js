// Phase 8, the re-review's Y7 (RP3's rule N897, without a test of its own until now): an action whose page is drawn
// again moves the focus to the page's h1 only when the focus went with the button pressed. A person who moved on while
// the answer was on its way - here to the "Dark mode" switch - keeps the focus where they put it. One case for each
// way the page does it: an administrator's change (done), Run sync, "Send test ticket", the employee's "I have read
// and agree", and a page refused while the two-step page holds the dashboard - on a wide screen the rail's button
// pressed keeps the focus.
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const ADMIN_PAGES = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/policies": { body: [POLICY] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                   auth_header_name: "", auth_header_set: false,
                                                   system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
};
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const button = (label) => buttonsIn($("view")).find((x) => x.textContent.trim() === label);
const rail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...ADMIN_PAGES, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// the answer held; meanwhile the person moves on to the theme switch; then the answer comes
async function movedOnMeanwhile(held, answer) {
  $("themeBtn").focus();
  held.resolve(answer);
  await wait(400);
  expect(document.activeElement).toBe($("themeBtn"));
}

describe("an administrator's page drawn again leaves a focus that was not lost where it is", () => {
  test("a change (Retire): the page drawn again, the focus still on the switch", async () => {
    const held = deferred();
    await admin({ "DELETE /api/portal/admin/policies/p1": () => held.promise });
    await press(rail("Policies"));
    await press(button("Retire"));
    await movedOnMeanwhile(held, { body: {} });
    expect(server.sent("GET /api/portal/admin/policies")).toHaveLength(2);        // drawn again
  });

  test("Run sync: the overview drawn again, the focus still on the switch", async () => {
    const held = deferred();
    await admin({ "POST /api/portal/admin/sync": () => held.promise });
    await press($("view").querySelector('[data-act="Adm.sync"]'));
    await movedOnMeanwhile(held, { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } });
    expect(server.sent("GET /api/portal/admin/overview")).toHaveLength(2);
  });

  test("Send test ticket: the page drawn again, its result said, the focus still on the switch", async () => {
    const held = deferred();
    await admin({ "POST /api/portal/admin/ticket-config/test": () => held.promise });
    await press(rail("Ticketing"));
    await press(button("Send test ticket"));
    await movedOnMeanwhile(held, { body: { ok: true } });
    expect(server.sent("GET /api/portal/admin/ticket-config")).toHaveLength(2);
    expect($("say").textContent).toBe("Test ticket sent.");
  });
});

describe("the employee's pages", () => {
  const POLICY_E = (acknowledged) => ({ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>",
                                        file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
  async function employee(routes = {}) {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                            "GET /api/portal/policies": { body: [POLICY_E(false)] }, ...routes });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
  }

  test("I have read and agree: the Policies page drawn again, the focus still on the switch", async () => {
    const held = deferred();
    await employee({ "POST /api/portal/policies/p1/ack": () => held.promise });
    await press($("sideNav").querySelector(`[data-args='["policies"]']`));     // its name holds the count
    server.on("GET /api/portal/policies", { body: [POLICY_E(true)] });
    await press(button("I have read and agree"));
    await movedOnMeanwhile(held, { body: { status: "acknowledged" } });
    expect(text($("view"))).toContain("Acknowledged");
  });

  test("a page refused while the two-step page holds the dashboard: on a wide screen the rail's button keeps it",
    async () => {
      const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
                     "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
      await employee({ "GET /api/portal/two-step": { body: { recovery_codes_left: 3 } },
                       "POST /api/portal/two-step/recovery-codes": { body: { recovery_codes: CODES } } });
      await press(rail("Two-step sign-in"));
      await press(button("Make new recovery codes"));
      document.querySelector("#empbody form input").value = "123456";
      await press(document.querySelector('#empbody form button[type="submit"]'));
      const training = rail("My training");
      await press(training);                                          // refused: the codes are shown this once
      expect($("view").querySelector("h1").textContent).toBe("Two-step sign-in");
      expect(document.activeElement).toBe(training);
    });
});
