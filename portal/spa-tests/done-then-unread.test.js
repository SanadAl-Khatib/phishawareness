// Phase 8, the manager's L1 and the re-review's Y2 (N1011): a change that went through is never said as failed, and
// what it did is never lost behind the failure of the read that draws its page again.
// - L1: the page was drawn again INSIDE the change's own `try`, so an error while drawing - an answer this page cannot
//   draw - was said as the change's refusal ("Not retired: ..." on a page left, the error's own words on its page),
//   though the change was made. Now the change's request alone is in its `try`; its page drawn again is the page's
//   own: an answer it cannot draw is that page's failure card, as Activity and Security already said it.
// - Y2: when the read after a change failed, its failure card - or, for an employee's page read again, its alert -
//   replaced what the change had said ("Test ticket sent." was wiped by "The ticketing settings could not be loaded").
//   Now the card leads with what was done, and its one alert says it first - the Security page's rule (FX130).
import process from "node:process";
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait, withF8 }
  from "./harness.js";

const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const UNREADABLE = "The portal sent an answer this page cannot read.";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/u1": { body: ANN },
  "GET /api/portal/admin/modules": { body: [MODULE] }, "GET /api/portal/admin/policies": { body: [POLICY] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                   auth_header_name: "", auth_header_set: false,
                                                   system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
};
let server, unhandled;

const onUnhandled = (reason) => { unhandled.push(String(reason)); };
beforeEach(() => {
  vi.useFakeTimers();
  unhandled = [];
  process.on("unhandledRejection", onUnhandled);
});
afterEach(() => {
  process.off("unhandledRejection", onUnhandled);
  expect(unhandled).toEqual([]);                                     // nothing thrown behind the page's back
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => document.querySelector("#view h1");
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label) => press(button(label));
const rail = (name) => press([...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name));
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN), ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// every text the status line, the alert line and the toast take from now on
function heard() {
  const took = [];
  for (const id of ["say", "oops", "toast"]) {
    const box = $(id);
    new MutationObserver(() => took.push(`${id}: ${box.textContent}`))
      .observe(box, { childList: true, characterData: true, subtree: true });
  }
  return () => took.filter((t) => !t.endsWith(": "));
}
// the failure card: its h1 names what could not be loaded, then what was done, then why; "Try again"; the focus on
// its h1; and its one alert says what was done first
function ledBy(done, what, why) {
  expect(text(h1())).toBe(`${what} could not be loaded`);
  expect(document.activeElement).toBe(h1());
  const card = h1().closest(".card");
  expect([...card.querySelectorAll("p")].map((p) => text(p))).toEqual([done, why]);
  expect(buttonsIn(card).map((b) => text(b))).toEqual(["Try again"]);
  expect(region("oops")).toBe(`${done} ${what} could not be loaded: ${why}`);
}

// each change, its page, what it says when done, the read that draws its page again, that page's words
const CHANGES = [
  ["Retire (a policy)", "Policies", () => tap("Retire"), "DELETE /api/portal/admin/policies/p1", { body: {} },
   "Policy retired.", "GET /api/portal/admin/policies", "The policies"],
  ["Retire (a module)", "Modules", () => tap("Retire"), "DELETE /api/portal/admin/modules/m1", { body: {} },
   "Module retired.", "GET /api/portal/admin/modules", "The training modules"],
  ["Save (ticketing)", "Ticketing", () => tap("Save"), "PUT /api/portal/admin/ticket-config", { body: {} },
   "Ticketing saved.", "GET /api/portal/admin/ticket-config", "The ticketing settings"],
  ["Send test ticket", "Ticketing", () => tap("Send test ticket"), "POST /api/portal/admin/ticket-config/test",
   { body: { ok: true } }, "Test ticket sent.", "GET /api/portal/admin/ticket-config", "The ticketing settings"],
  ["Save policy (settings)", "Settings", () => tap("Save policy"), "PUT /api/portal/admin/settings", { body: {} },
   "Settings saved.", "GET /api/portal/admin/settings", "The settings"],
  ["Run sync", "Overview", () => press($("view").querySelector('[data-act="Adm.sync"]')), "POST /api/portal/admin/sync",
   { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } }, "Synced 1 employees, 0 change(s).",
   "GET /api/portal/admin/overview", "The overview"],
];

describe("a change that went through, its page read again: the read fails (Y2)", () => {
  test.each(CHANGES)("%s: the failure card leads with what was done; its one alert says it first",
    async (_, page, act, key, answer, done, read, what) => {
      await admin({ [key]: answer });
      if (page !== "Overview") await rail(page);
      server.on(read, BUSY);
      const said = heard();
      await act();
      await wait(200);
      ledBy(done, what, BUSY_WORDS);
      expect(said()).not.toContain(`toast: ${done}`);                  // said once - in the alert, not twice
    });

  test("a failed test ticket, its page then not read: the result first, as a sentence of its own", async () => {
    await admin({ "POST /api/portal/admin/ticket-config/test": { body: { ok: false, reason: "timeout" } } });
    await rail("Ticketing");
    server.on("GET /api/portal/admin/ticket-config", BUSY);
    await tap("Send test ticket");
    await wait(200);
    expect(region("oops")).toBe(`Test ticket failed: timeout. The ticketing settings could not be loaded: ${BUSY_WORDS}`);
  });

  test("the page left while it is read again: what was done is said on the page chosen - nothing drawn there",
    async () => {
      const held = deferred();
      await admin({ "DELETE /api/portal/admin/policies/p1": { body: {} } });
      await rail("Policies");
      server.on("GET /api/portal/admin/policies", () => held.promise);
      await tap("Retire");
      await rail("Employees");
      held.resolve({ body: [POLICY] });
      await wait(400);
      expect(text(h1())).toBe("Employees");
      expect(region("toast")).toBe(withF8("Policy retired."));     // the sign-in's first toast (A56-2, N1959)
    });

  test("Assign: the employee's page stays as it was drawn; its alert says what was done, then the failed read",
    async () => {
      await admin({ "POST /api/portal/admin/employees/u1/assign": { body: { status: "assigned" } } });
      await rail("Employees");
      await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
      server.on("GET /api/portal/admin/employees/u1", BUSY);
      await tap("Assign");
      await wait(200);
      expect(text(h1())).toBe("Ann Lee");                              // the page drawn before stays
      expect(region("oops")).toBe(`Module assigned. The employee's page could not be loaded again: ${BUSY_WORDS}`);
    });
});

describe("a reset of an employee's two-step sign-in that went through, the employee's page read again (Y2)", () => {
  const RESET = "POST /api/portal/admin/employees/u1/reset-two-step";
  const WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
    + "again at their next sign-in.";
  async function reset(again) {
    await admin({ [RESET]: { body: { id: "u1", email: ANN.email, two_step: false } } });
    await rail("Employees");
    await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
    server.on("GET /api/portal/admin/employees/u1", again);
    await tap("Reset two-step sign-in");
    $("rc").value = "123456";
    $("rc").focus();
    $("reset-dlg").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
  }

  test("the read fails: the page stays, Not set up; ONE alert says the reset first, then the failed read", async () => {
    await reset(BUSY);
    expect($("emp-two-step").textContent).toBe("Not set up");
    expect(region("oops")).toBe(`${WORDS} The employee's page could not be loaded again: ${BUSY_WORDS}`);
    expect(region("say")).toBe("");
  });

  test("the read works: the reset said as before", async () => {
    await reset({ body: { ...ANN, two_step: false } });
    expect([region("say"), region("oops")]).toEqual([WORDS, ""]);
  });
});

describe("a change that went through, its page cannot be drawn: the page's own failure, never the change's (L1)", () => {
  // an answer of a shape the page cannot draw - what a server of another version, or a broken one, could send
  test.each(CHANGES)("%s: its page's card, \"cannot read\", led by what was done - nothing said as refused",
    async (_, page, act, key, answer, done, read, what) => {
      await admin({ [key]: answer });
      if (page !== "Overview") await rail(page);
      server.on(read, { body: null });
      const said = heard();
      await act();
      await wait(200);
      ledBy(done, what, UNREADABLE);
      expect(said().join(" | ")).not.toMatch(/Not (retired|saved|synced)|not sent|Cannot read|is not/);
    });

  test("View, its answer one the page cannot draw: the employee's page's own card - nothing thrown", async () => {
    await admin({ "GET /api/portal/admin/employees/u1": { body: null } });
    await rail("Employees");
    await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
    expect(text(h1())).toBe("The employee's page could not be loaded");
    expect(text(h1().closest(".card"))).toContain(UNREADABLE);
    expect(region("oops")).toBe(UNREADABLE);
  });

  test("Assign: the employee's page stays; its alert says what was done, then that it cannot read the answer",
    async () => {
      await admin({ "POST /api/portal/admin/employees/u1/assign": { body: { status: "assigned" } } });
      await rail("Employees");
      await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
      server.on("GET /api/portal/admin/employees/u1", { body: null });
      await tap("Assign");
      await wait(200);
      expect(text(h1())).toBe("Ann Lee");
      expect(region("oops")).toBe(`Module assigned. The employee's page could not be loaded again: ${UNREADABLE}`);
    });
});

describe("the employee's \"I have read and agree\"", () => {
  const POLICY_E = (acknowledged) => ({ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>",
                                        file_name: null, acknowledged,
                                        acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
  async function agree(again) {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/policies": { body: [POLICY_E(false)] },
                            "POST /api/portal/policies/p1/ack": { body: { status: "acknowledged" } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await rail("Policies");
    server.on("GET /api/portal/me", again);
    await tap("I have read and agree");
    await wait(200);
  }
  const card = (done, why) => {
    expect(text(h1())).toBe("Your training could not be loaded");
    expect(document.activeElement).toBe(h1());
    expect([...h1().closest(".card").querySelectorAll("p")].map((p) => text(p))).toEqual([done, why]);
    expect(region("oops")).toBe(`${done} Your training could not be loaded: ${why}`);
  };

  test("the dashboard read again fails: its card leads with \"Policy acknowledged.\" (Y2)", async () => {
    await agree(BUSY);
    card("Policy acknowledged.", BUSY_WORDS);
  });

  test("the dashboard cannot be drawn: its own card, never \"Not acknowledged\" (L1)", async () => {
    await agree({ body: null });
    card("Policy acknowledged.", UNREADABLE);
  });
});
