// Phase 8, the fix round of the re-review: the accessibility review's A-1 (MEDIUM). Since item 5 every refusal of a
// change is said in the alert line - at the page's TOP, above the page, out of the flow of nothing - while the focus
// stays on the button pressed, often a screen or more below it (Modules' "Create module" under its table and form,
// Policies' "Publish policy", a long policy's "I have read and agree", "Submit answers" at a lesson's foot, Retire in
// a long table; on a phone nearly every change): nothing in the window changed - a screen reader heard it, a sighted
// keyboard or mouse user did not see it, and a magnifier user zoomed on the form never would. Now the refusal is also
// said right under the control that was pressed, while its page is the one shown: in sight where the person looks;
// the focus stays where it is; the page moves only to bring that line into view (A56-8 - in-sight-of-toasts.test.js);
// heard once (that line is no live region - the alert line is
// the one heard); the next message, or the page drawn again, takes it away. A refusal for a page left is named in
// the alert line alone (F1 point 10b) - nothing is put into a page it was not about.
import process from "node:process";
import { NETWORK, buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait }
  from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const POLICY = (id, title) => ({ id, title, version: "1.0", acks: 0, of_users: 1, triggers_remediation: false,
                                 active: true, file_name: null });
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/policies": { body: [POLICY("p1", "Acceptable use"), POLICY("p2", "Clean desk")] },
};
const CREATE = "POST /api/portal/admin/modules";
const TAKEN = "A module with this key already exists.";
const BUSY_WORDS = "The server is busy - try again in a moment.";
const NO_ANSWER = "The portal did not answer - try again.";
const SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
let server;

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
const lines = () => [...document.querySelectorAll(".refusal-under")];
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const button = (label) => buttonsIn($("view")).find((b) => text(b) === label);
const rail = (name) => press([...$("sideNav").querySelectorAll("button")]
  .find((b) => text(b) === name || text(b).startsWith(`${name},`)));
async function admin(routes = {}) {
  server = portalServer({ ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  return page;
}
// the Modules page's form at its foot, filled in so that it is sent
async function modulesFilled() {
  await rail("Modules");
  $("mKey").value = "remediation-desk";
  $("mTitle").value = "Clean desk";
  $("mQ").value = "[]";
}
// the line under a control: the element right after it, holding the words
const under = (el) => el.nextElementSibling && el.nextElementSibling.classList.contains("refusal-under")
  ? el.nextElementSibling.textContent : null;

describe("a refusal is said where the person looks - under the control pressed (A-1)", () => {
  test("Create module at the foot of Modules: under the button, the focus kept on it; the alert line says it too",
    async () => {
      await admin({ [CREATE]: { status: 409, body: { detail: TAKEN } } });
      await modulesFilled();
      const b = button("Create module");
      await press(b);
      expect(region("oops")).toBe(TAKEN);
      expect(under(b)).toBe(TAKEN);
      expect(lines()).toHaveLength(1);
      expect(document.activeElement).toBe(b);
    });

  test("the line is no live region - the alert line is the one heard; small words of the page", async () => {
    await admin({ [CREATE]: { status: 409, body: { detail: TAKEN } } });
    await modulesFilled();
    await press(button("Create module"));
    const [line] = lines();
    expect([line.tagName, line.getAttribute("role"), line.getAttribute("aria-live")]).toEqual(["P", null, null]);
    expect(line.classList.contains("small")).toBe(true);
    expect(line.closest("[aria-live], [role='alert'], [role='status']")).toBeNull();
  });

  test("no answer at all: the page's own words under the button", async () => {
    await admin({ [CREATE]: NETWORK });
    await modulesFilled();
    const b = button("Create module");
    await press(b);
    expect([region("oops"), under(b)]).toEqual([NO_ANSWER, NO_ANSWER]);
  });

  test("Retire in a table: under that row's Retire, in its own cell - the other row's has none", async () => {
    await admin({ "DELETE /api/portal/admin/policies/p2": { status: 503, body: { detail: BUSY_WORDS } } });
    await rail("Policies");
    const [first, second] = buttonsIn($("view")).filter((b) => text(b) === "Retire");
    await press(second);
    expect(under(second)).toBe(BUSY_WORDS);
    expect(under(first)).toBeNull();
    expect(lines()[0].closest("td")).toBe(second.closest("td"));
  });

  test("an employee's \"I have read and agree\": under it", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages({ unacked_policies: 1 }),
                            "GET /api/portal/policies": { body: [{ id: "p1", title: "Acceptable use", version: "1.0",
                                                                   body_html: "<p>Text.</p>", file_name: null,
                                                                   acknowledged: false, acknowledged_at: null }] },
                            "POST /api/portal/policies/p1/ack": { status: 503, body: { detail: BUSY_WORDS } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await rail("Policies");
    const b = button("I have read and agree");
    await press(b);
    expect(under(b)).toBe(BUSY_WORDS);
    expect(document.activeElement).toBe(b);
  });

  test("a form sent with Enter in a field (Create account): under the form's button", async () => {
    server = portalServer({ "GET /api/portal/auth/session": { status: 401, body: { detail: "Signed out.",
                                                                                     code: "signed_out" } },
                            "GET /api/portal/auth/login/state": { status: 401, body: { detail: "none" } },
                            "POST /api/portal/auth/register": { status: 503, body: { detail: BUSY_WORDS } } });
    const page = loadPortal();
    page.App.boot();
    page.Emp.authScreen("register");
    await wait(200);
    $("re").value = "ann@example.test";
    $("re").focus();
    $("re").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    const send = $("re").form.querySelector('button[type="submit"]');
    expect(under(send)).toBe(BUSY_WORDS);
    expect(document.activeElement).toBe($("re"));                        // the focus stays where it was
  });

  test("the next message takes it away - a second refusal leaves one line, its own words", async () => {
    await admin({ [CREATE]: [{ status: 409, body: { detail: TAKEN } }, { status: 503, body: { detail: BUSY_WORDS } }] });
    await modulesFilled();
    const b = button("Create module");
    await press(b);
    await press(b);
    expect(lines().map((l) => l.textContent)).toEqual([BUSY_WORDS]);
    expect(under(b)).toBe(BUSY_WORDS);
  });

  test("a status said after it takes it away too", async () => {
    const page = await admin({ [CREATE]: { status: 409, body: { detail: TAKEN } } });
    await modulesFilled();
    await press(button("Create module"));
    page.App.say("Download started.");
    expect(lines()).toHaveLength(0);
  });

  test("its page left before the answer: named in the alert line - nothing put into the page shown now", async () => {
    const held = deferred();
    await admin({ "DELETE /api/portal/admin/policies/p1": () => held.promise });
    await rail("Policies");
    await press(buttonsIn($("view")).find((b) => text(b) === "Retire"));
    await rail("Employees");
    held.resolve({ status: 503, body: { detail: BUSY_WORDS } });
    await wait(200);
    expect(region("oops")).toBe(`Not retired: ${BUSY_WORDS}`);
    expect(lines()).toHaveLength(0);
  });

  test("a lesson that cannot be opened (its read refused): under the button that opens it", async () => {
    const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                        module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/assignments": { body: ASSIGNED },
                            "GET /api/portal/assignments/a1": { status: 503, body: { detail: BUSY_WORDS } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    const open = $("view").querySelector('[data-act="Emp.openModule"]');
    await press(open);
    expect([region("oops"), under(open)]).toEqual([BUSY_WORDS, BUSY_WORDS]);
    expect(document.activeElement).toBe(open);
  });

  test("a change paused for the code on a new network, then refused: still under the control pressed", async () => {
    await admin({ [CREATE]: [{ status: 401, body: { detail: SENTENCE, code: "confirm_again" } },
                             { status: 409, body: { detail: TAKEN } }],
                  "POST /api/portal/admin/auth/session/confirm": { body: { status: "ok" } } });
    await modulesFilled();
    const b = button("Create module");
    await press(b);
    expect($("confirm-dlg").open).toBe(true);
    $("cc").value = "123456";
    $("cc").focus();
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(CREATE)).toHaveLength(2);
    expect(under(b)).toBe(TAKEN);
  });

  test("a change sent before the right code and paused after it goes again without asking - still said under its "
    + "control", async () => {
    const late = deferred();
    const PAUSED = { status: 401, body: { detail: SENTENCE, code: "confirm_again" } };
    await admin({ "DELETE /api/portal/admin/policies/p1": [() => late.promise, { status: 503, body: { detail: BUSY_WORDS } }],
                  "DELETE /api/portal/admin/policies/p2": [PAUSED, { status: 503, body: { detail: "Not now." } }],
                  "POST /api/portal/admin/auth/session/confirm": { body: { status: "ok" } } });
    await rail("Policies");
    const [first, second] = buttonsIn($("view")).filter((b) => text(b) === "Retire");
    await press(first);                                                   // on its way
    await press(second);                                                  // paused: the code is asked
    expect($("confirm-dlg").open).toBe(true);
    $("cc").value = "123456";
    $("cc").focus();
    $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(under(second)).toBe("Not now.");
    late.resolve(PAUSED);                                                 // the first one's pause, heard after the code
    await wait(200);
    expect($("confirm-dlg").open).toBe(false);
    expect(server.sent("DELETE /api/portal/admin/policies/p1")).toHaveLength(2);
    expect(under(first)).toBe(BUSY_WORDS);
    expect(under(second)).toBeNull();
  });

  test("a refusal of a request no press sent - a read the page makes by itself later: no line", async () => {
    const page = await admin({ "DELETE /api/portal/admin/policies/p1": { status: 503, body: { detail: BUSY_WORDS } },
                               "GET /api/portal/admin/later": { status: 503, body: { detail: "Later." } } });
    await rail("Policies");
    await press(buttonsIn($("view")).find((b) => text(b) === "Retire"));     // a press: its line
    expect(lines()).toHaveLength(1);
    page.App.say("");
    await page.App.api("/api/portal/admin/later").catch((e) => page.App.fail(e));
    expect(region("oops")).toBe("");                                      // said in the alert line, 100 ms on
    await wait(200);
    expect(region("oops")).toBe("Later.");
    expect(lines()).toHaveLength(0);                                      // never under the last control pressed
  });
});
