// Phase 8, the re-review's Y5 and the manager's N1014 - one focus rule for both rails: (a) a redraw is never felt by
// the focus - the employee's rail is drawn again whenever the dashboard is (the Policies count can change), and a
// focus on one of its buttons fell to the page body, from where the page sent it to the h1, out of the rail; now it
// stays on that page's button drawn again; (b) a page chosen in the rail moves the focus to the new page's h1 unless
// the person moved it while the page was read - the employee's rail took it there whatever the person did meanwhile;
// (c) with the phone's drawer open a focus that was lost goes into the drawer, on its marked page - the page behind it
// is inert, and its h1 cannot take the focus, which stayed on the body inside an open drawer.
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const POLICY = (acknowledged) => ({ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>",
                                    file_name: null, acknowledged,
                                    acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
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
const page = (k) => $("sideNav").querySelector(`[data-args='["${k}"]']`);       // the rail's button for page k
const h1 = () => $("view").querySelector("h1");
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
async function employee(routes = {}, options = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                          "GET /api/portal/policies": { body: [POLICY(false)] }, ...routes });
  const shown = loadPortal(options);
  shown.App.boot();
  shown.App.enter("employee");
  await wait(200);
}
// "I have read and agree" pressed, its answer held: the Policies page is drawn again - and the rail with it - when
// the answer comes
async function agreeHeld() {
  const held = deferred();
  server.on("POST /api/portal/policies/p1/ack", () => held.promise);
  await press(page("policies"));
  server.on("GET /api/portal/policies", { body: [POLICY(true)] });
  server.on("GET /api/portal/me", employeePages({ unacked_policies: 0 })["GET /api/portal/me"]);
  await press(button("I have read and agree"));
  return held;
}
const ANSWERED = { body: { status: "acknowledged" } };

describe("(a) a redraw is never felt by the focus", () => {
  test("on one of the rail's buttons when the rail is drawn again: that page's button, drawn again, keeps it",
    async () => {
      await employee();
      const held = await agreeHeld();
      const history = page("history");
      history.focus();
      held.resolve(ANSWERED);
      await wait(400);
      expect(text($("view"))).toContain("Acknowledged");                 // the page and the rail drawn again
      expect(page("history")).not.toBe(history);
      expect(document.activeElement).toBe(page("history"));
      expect(text(h1())).toBe("Policies");                               // the page shown is still Policies
    });

  test("on the button whose count changed: the same page's button keeps it, its new name heard", async () => {
    await employee();
    const held = await agreeHeld();
    page("policies").focus();
    held.resolve(ANSWERED);
    await wait(400);
    expect(document.activeElement).toBe(page("policies"));
    expect(page("policies").querySelector(".pill")).toBeNull();          // nothing waits any more
  });
});

describe("(b) a page chosen in the rail takes the focus to its h1 - unless the person moved it meanwhile", () => {
  test("the employee's History, its read held, the person on the theme switch meanwhile: it stays there", async () => {
    const held = deferred();
    await employee({ "GET /api/portal/history": () => held.promise });
    await press(page("history"));
    $("themeBtn").focus();
    held.resolve({ body: [] });
    await wait(400);
    expect(text($("empbody"))).toBe("No attempts yet.");
    expect(document.activeElement).toBe($("themeBtn"));
  });

  test("the employee's History, the focus left where it was: the new page's h1 takes it", async () => {
    const held = deferred();
    await employee({ "GET /api/portal/history": () => held.promise });
    await press(page("history"));
    held.resolve({ body: [] });
    await wait(400);
    expect(document.activeElement).toBe(h1());
    expect(text(h1())).toBe("History");
  });

  test("a page of the employee's drawn at once: its h1 takes the focus from the rail", async () => {
    await employee();
    await press(page("policies"));
    expect(document.activeElement).toBe(h1());
    expect(text(h1())).toBe("Policies");
  });

  describe("the administrator's rail, alike", () => {
    async function admin(routes) {
      server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                              "GET /api/portal/admin/overview": OVERVIEW, ...routes });
      const shown = loadPortal();
      shown.App.boot();
      shown.App.enter("admin");
      await wait(200);
    }

    test("its read held, the person on the theme switch meanwhile: it stays there", async () => {
      const held = deferred();
      await admin({ "GET /api/portal/admin/employees": () => held.promise });
      await press(page("employees"));
      $("themeBtn").focus();
      held.resolve({ body: [] });
      await wait(400);
      expect(text(h1())).toBe("Employees");
      expect(document.activeElement).toBe($("themeBtn"));
    });

    test("its read held, the focus left on the rail: the new page's h1 takes it", async () => {
      const held = deferred();
      await admin({ "GET /api/portal/admin/employees": () => held.promise });
      await press(page("employees"));
      expect(document.activeElement).toBe(page("employees"));             // the rail drawn again keeps it (a)
      held.resolve({ body: [] });
      await wait(400);
      expect(document.activeElement).toBe(h1());
      expect(text(h1())).toBe("Employees");
    });
  });
});

describe("(c) on a phone, with the drawer open, a focus that was lost goes into the drawer", () => {
  test("the answer comes while the drawer is open and the focus is nowhere: the drawer's marked page takes it",
    async () => {
      await employee({}, { phone: true });
      $("menuBtn").click();
      const held = deferred();
      server.on("POST /api/portal/policies/p1/ack", () => held.promise);
      await press(page("policies"));                                     // the drawer closes, the page drawn
      server.on("GET /api/portal/policies", { body: [POLICY(true)] });
      await press(button("I have read and agree"));
      $("menuBtn").click();                                              // the drawer, while the answer is on its way
      document.activeElement.blur();                                     // a press on its empty part: the focus is lost
      expect(document.activeElement).toBe(document.body);
      held.resolve(ANSWERED);
      await wait(400);
      expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(true);
      expect(document.activeElement).toBe(page("policies"));
      expect(page("policies").getAttribute("aria-current")).toBe("page");
    });

  describe("an administrator's page drawn again, alike", () => {
    const POLICY_A = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                       triggers_remediation: false, active: true, file_name: null };
    test.each([
      ["a change (Retire)", "policies", "DELETE /api/portal/admin/policies/p1", "Retire", { body: {} }],
      ["Run sync", "overview", "POST /api/portal/admin/sync", null,
       { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } }],
      ["Send test ticket", "ticketing", "POST /api/portal/admin/ticket-config/test", "Send test ticket",
       { body: { ok: true } }],
    ])("%s answered while the drawer is open and the focus is nowhere: the drawer's marked page takes it",
      async (_, where, key, label, answer) => {
        const held = deferred();
        server = portalServer({
          "GET /api/portal/admin/auth/session": session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
          "GET /api/portal/admin/policies": { body: [POLICY_A] }, "GET /api/portal/admin/modules": { body: [] },
          "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                           auth_header_name: "", auth_header_set: false,
                                                           system_label: "Jira" } },
          "GET /api/portal/admin/tickets": { body: [] }, [key]: () => held.promise });
        const shown = loadPortal({ phone: true });
        shown.App.boot();
        shown.App.enter("admin");
        await wait(200);
        if (where !== "overview") {
          $("menuBtn").click();
          await press(page(where));                                      // the drawer closes, the page drawn
        }
        await press(label ? button(label) : $("view").querySelector('[data-act="Adm.sync"]'));
        $("menuBtn").click();
        document.activeElement.blur();
        held.resolve(answer);
        await wait(400);
        expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(true);
        expect(document.activeElement).toBe(page(where));
      });
  });

  test("on one of the drawer's page buttons when the rail is drawn again: that button, drawn again, keeps it",
    async () => {
      await employee({}, { phone: true });
      $("menuBtn").click();
      const held = deferred();
      server.on("POST /api/portal/policies/p1/ack", () => held.promise);
      await press(page("policies"));
      server.on("GET /api/portal/policies", { body: [POLICY(true)] });
      await press(button("I have read and agree"));
      $("menuBtn").click();
      page("history").focus();
      held.resolve(ANSWERED);
      await wait(400);
      expect(document.activeElement).toBe(page("history"));
    });
});
