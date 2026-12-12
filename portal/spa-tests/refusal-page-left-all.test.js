// F1 point 10b (Phase 7b's Gate 2; the manager's call after point 10 - N648's pattern): every change of the page
// whose refusal can land on a page that was left names the change. Point 10 named the Activity review's three
// dialogs and the reset; the page's other changes still said a refusal in its own words alone wherever the person was
// by then - "The server is busy - try again in a moment." on the Policies page, about a Sync on the Overview. Now, only
// on that path, it is "<what was refused>: <the refusal's own sentence>": the administrator's "Not synced: ", "Not
// assigned: ", "Not published: " (Publish, Upload & publish), "Not retired: ", "Not created: ", "Not saved: "
// (Ticketing, Settings), "Test ticket not sent: ", "Connection not tested: "; the employee's "Not ended: ",
// "Not forgotten: ", "Not reported: " (the Security page), "Not acknowledged: " (a policy), "Not submitted: " (a
// lesson's answers). In the alert line (since item 5 every refusal stays there - it was a toast for most); on its own
// page in its own words, as before; once; never
// dropped. A success that lands on a page left says what it said before.
import { NETWORK, deferred, employeePages, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait, buttonsIn
} from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const EMP_SESSION = "GET /api/portal/auth/session";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMPLOYEES = "GET /api/portal/admin/employees";
const DETAIL = "GET /api/portal/admin/employees/u1";
const MODULES = "GET /api/portal/admin/modules";
const POLICIES = "GET /api/portal/admin/policies";
const TICKET_CONFIG = "GET /api/portal/admin/ticket-config";
const SETTINGS = "GET /api/portal/admin/settings";
const SIC = "GET /api/portal/admin/sign-in-countries";
const PUT_SETTINGS = "PUT /api/portal/admin/settings";
const SECURITY = "GET /api/portal/security";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const ADMIN_PAGES = {
  [OVERVIEW_READ]: OVERVIEW, [EMPLOYEES]: { body: [ANN] }, [DETAIL]: { body: ANN }, [MODULES]: { body: [MODULE] },
  [POLICIES]: { body: [POLICY] },
  [TICKET_CONFIG]: { body: { enabled: false, webhook_url: "", auth_header_name: "", auth_header_set: false,
                             system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  [SETTINGS]: { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1", pa_service_token_set: true,
                        onboarding_floor: 30, inperson_after_days: 14 } },
  [SIC]: { body: { mode: "off", countries: [] } },
};
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const WRONG_WORDS = "That code is not right. Type the code your authenticator app shows now.";
const NO_ANSWER_CODE = "The portal did not answer - try again with a new code: the one you typed may have been used.";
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
const current = () => document.querySelector("#sideNav [aria-current=page]").textContent.trim();
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
async function tap(label, root) {
  const b = button(label, root);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function tapAct(act) {
  const b = document.querySelector(`#view [data-act="${act}"]`);
  b.focus();
  b.click();
  await wait(200);
}
const fill = (values) => { for (const [id, value] of Object.entries(values)) $(id).value = value; };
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
// closed by the browser itself (a second Escape, the focus outside it - FX20)
function closedAnyway(id) {
  document.activeElement.blur();
  pressEscape({ held: false });
  expect($(id).open).toBe(false);
}

// --- the administrator's changes -------------------------------------------------------------------------------
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...ADMIN_PAGES, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// [the change, its page, how it is pressed, its request, its beginning, its success's answer]
const ADMIN_CHANGES = [
  ["Sync", "Overview", () => tapAct("Adm.sync"), "POST /api/portal/admin/sync", "Not synced: ",
   { body: { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 } }],
  ["Assign", "Employees", async () => { await tap("View", $("admbody")); await tap("Assign"); },
   "POST /api/portal/admin/employees/u1/assign", "Not assigned: ", { body: { status: "assigned" } }],
  ["Publish policy", "Policies", () => { fill({ pcTitle: "Clean desk" }); return tap("Publish policy"); },
   "POST /api/portal/admin/policies", "Not published: ", { body: { assigned_remediation_to: 0 } }],
  ["Upload & publish", "Policies", () => {
    fill({ puTitle: "Data handling" });
    Object.defineProperty($("puFile"), "files", { value: [new File(["%PDF-1.4"], "policy.pdf")] });
    return tap("Upload & publish");
  }, "POST /api/portal/admin/policies/upload", "Not published: ", { body: { assigned_remediation_to: 0 } }],
  ["Retire (a policy)", "Policies", () => tap("Retire"), "DELETE /api/portal/admin/policies/p1", "Not retired: ",
   { body: {} }],
  ["Create module", "Modules", () => { fill({ mKey: "remediation-desk", mTitle: "Clean desk" });
                                       return tap("Create module"); },
   "POST /api/portal/admin/modules", "Not created: ", { body: {} }],
  ["Retire (a module)", "Modules", () => tap("Retire"), "DELETE /api/portal/admin/modules/m1", "Not retired: ",
   { body: {} }],
  ["Save (ticketing)", "Ticketing", () => tap("Save"), "PUT /api/portal/admin/ticket-config", "Not saved: ",
   { body: {} }],
  ["Send test ticket", "Ticketing", () => tap("Send test ticket"), "POST /api/portal/admin/ticket-config/test",
   "Test ticket not sent: ", { body: { ok: true } }],
  ["Save policy (settings)", "Settings", () => tap("Save policy"), PUT_SETTINGS, "Not saved: ", { body: {} }],
  ["Save connection (settings), no code typed", "Settings", () => tap("Save connection"), PUT_SETTINGS,
   "Not saved: ", { body: {} }],
  ["Test connection", "Settings", () => tap("Test connection"), "POST /api/portal/admin/settings/test",
   "Connection not tested: ", { body: { ok: true, employees: 1 } }],
];
const otherThan = (label) => (label === "Policies" ? "Modules" : "Policies");

describe("an administrator's change refused after another page was chosen: the refusal names the change", () => {
  test.each(ADMIN_CHANGES)("%s on %s", async (_, label, act, key, named) => {
    const held = deferred();
    await admin({ [key]: () => held.promise });
    await tap(label);
    await act();
    expect(server.sent(key)).toHaveLength(1);
    const other = otherThan(label);
    await tap(other);
    const focus = document.activeElement, said = heard();
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([`oops: ${named}${BUSY_WORDS}`]);        // once, in the alert line (item 5)
    expect(current()).toBe(other);
    expect(document.activeElement).toBe(focus);
  });

  test.each(ADMIN_CHANGES)("%s on %s refused on its own page: the refusal's own words (as before)",
    async (_, label, act, key) => {
      await admin({ [key]: BUSY });
      await tap(label);
      const said = heard();
      await act();
      await wait(400);
      expect(said()).toEqual([`oops: ${BUSY_WORDS}`]);
    });

  // since RP4 the two tests' results stay in the message line, where they were a toast (messages-stay.test.js)
  const STAYS = ["Send test ticket", "Test connection"];
  test.each(ADMIN_CHANGES)("%s on %s - its success on a page left says what it said before (never named)",
    async (change, label, act, key, named, yes) => {
      const held = deferred();
      await admin({ [key]: () => held.promise });
      await tap(label);
      await act();
      await tap(otherThan(label));
      const said = heard();
      held.resolve(yes);
      await wait(400);
      const channel = STAYS.includes(change) ? "say: " : "toast: ";
      expect(said()).toHaveLength(1);
      expect(said()[0].startsWith(channel)).toBe(true);
      expect(said()[0].startsWith(`${channel}${named}`)).toBe(false);
    });
});

describe("Settings' code refusals after another page was chosen: named in the alert line, nothing marked", () => {
  async function saveWithCode(answer) {
    const held = deferred();
    await admin({ [PUT_SETTINGS]: () => held.promise });
    await tap("Settings");
    fill({ sTid: "t2", sCode: "123456" });
    await tap("Save connection");
    expect(server.sent(PUT_SETTINGS)).toHaveLength(1);
    await tap("Policies");
    const focus = document.activeElement, said = heard();
    held.resolve(answer);
    await wait(400);
    expect(current()).toBe("Policies");
    expect(document.activeElement).toBe(focus);
    return said();
  }
  test("a wrong code: named, with the tries left", async () => {
    const said = await saveWithCode({ status: 403, body: { detail: WRONG_WORDS, code: "wrong_code", tries_left: 2 } });
    expect(said).toEqual([`oops: Not saved: ${WRONG_WORDS} 2 tries left.`]);
  });
  test("a code needed: named", async () => {
    const NEEDED = "Changing the PhishAwareness connection needs your own code - type the code from your "
      + "authenticator app.";                                         // routes_admin.CONNECTION_CODE
    const said = await saveWithCode({ status: 403, body: { detail: NEEDED, code: "code_needed" } });
    expect(said).toEqual([`oops: Not saved: ${NEEDED}`]);
  });
  test("no answer with a code typed: named, the spent code's sentence", async () => {
    const said = await saveWithCode(NETWORK);
    expect(said).toEqual([`oops: Not saved: ${NO_ANSWER_CODE}`]);
  });
  test("on its own page (as before): a wrong code at its field", async () => {
    await admin({ [PUT_SETTINGS]: { status: 403, body: { detail: WRONG_WORDS, code: "wrong_code", tries_left: 2 } } });
    await tap("Settings");
    fill({ sTid: "t2", sCode: "123456" });
    await tap("Save connection");
    await wait(200);
    expect($("sCode-error").textContent).toBe(`${WRONG_WORDS} 2 tries left.`);
    expect($("sCode").getAttribute("aria-invalid")).toBe("true");
  });
});

// --- the employee's changes ------------------------------------------------------------------------------------
const AT = "2026-11-28T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
  sign_ins: [], events: [], wrong_passwords: [],
};
const END = "POST /api/portal/security/sessions/s2/end";
const FORGET = "POST /api/portal/security/devices/d1/forget";
const WASNT = "POST /api/portal/security/wasnt-me";
const ACK = "POST /api/portal/policies/p1/ack";
const LESSON = "GET /api/portal/assignments/a1";
const EXAM = "POST /api/portal/assignments/a1/exam";
const GONE = "No such sign-in or device of yours is still there.";
const ASSIGNMENT = { id: "a1", status: "assigned", reason: "manual", best_score: 0,
                     module: { title: "USB safety", kind: "remediation", level: 1, description: "Removable media." } };
const LESSON_BODY = { module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60,
                                video_embed_url: null, resource_url: null, lesson_html: "<p>Lesson.</p>" },
                      questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }],
                      unlocked: true, watched_seconds: 60 };
const EMP_POLICY = { id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>", file_name: null,
                     acknowledged: false, acknowledged_at: null };
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(),
                          "GET /api/portal/assignments": { body: [ASSIGNMENT] },
                          "GET /api/portal/policies": { body: [EMP_POLICY] },
                          [SECURITY]: { body: LISTS }, [LESSON]: { body: LESSON_BODY }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
async function toLesson() {
  await tap("Start");
  expect(text($("view").querySelector("h1"))).toContain("USB safety");
  document.querySelector('input[name="q0"][value="1"]').checked = true;
}
const back = async () => {
  [...$("view").querySelectorAll("button")].find((b) => b.textContent.includes("Back to my training")).click();
  await wait(200);
};
// [the change, how its page is reached and the change pressed (its request held), how the page is left, its
//  request, its beginning, the channel]
const EMPLOYEE_CHANGES = [
  ["End", async () => { await tap("Security"); await tap("End"); }, () => tap("My training"), END, "Not ended: ",
   "oops"],
  ["Forget", async () => {
    await tap("Security");
    await tap("Forget");
    await tap("Yes, forget it", $("forget-dlg"));
    closedAnyway("forget-dlg");
  }, () => tap("My training"), FORGET, "Not forgotten: ", "oops"],
  ["This wasn't me", async () => {
    await tap("Security");
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", $("wasnt-dlg"));
    closedAnyway("wasnt-dlg");
  }, () => tap("My training"), WASNT, "Not reported: ", "oops"],
  ["I have read and agree", async () => { await tap("Policies"); await tap("I have read and agree"); },
   () => tap("My training"), ACK, "Not acknowledged: ", "oops"],
  ["Submit answers", async () => { await toLesson(); await tap("Submit answers"); }, back, EXAM, "Not submitted: ",
   "oops"],
];

describe("an employee's change refused after another page was chosen: the refusal names the change", () => {
  test.each(EMPLOYEE_CHANGES)("%s", async (_, change, leave, key, named, channel) => {
    const held = deferred();
    await employee({ [key]: () => held.promise });
    await change();
    expect(server.sent(key)).toHaveLength(1);
    await leave();
    const focus = document.activeElement, said = heard(), reads = server.sent(SECURITY).length;
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([`${channel}: ${named}${BUSY_WORDS}`]);
    expect(document.activeElement).toBe(focus);
    expect(server.sent(SECURITY)).toHaveLength(reads);              // the Security lists not read for a page left
  });

  // (the two dialogs closed anyway first - FX20: with a dialog open, a refusal is said in it, as before)
  test.each(EMPLOYEE_CHANGES)("%s refused on its own page: the refusal's own words (as before)",
    async (_, change, __, key, named, channel) => {
      const held = deferred();
      await employee({ [key]: () => held.promise });
      await change();
      const said = heard();
      held.resolve(BUSY);
      await wait(400);
      expect(said()).toEqual([`${channel}: ${BUSY_WORDS}`]);
    });

  test.each([["with words", GONE, GONE], ["with no words", "", "That sign-in is no longer waiting for a code."]])(
    "End answered 404 %s after another page was chosen: named, once - the Security lists not read for it",
    async (_, detail, words) => {
      const held = deferred();
      await employee({ [END]: () => held.promise });
      await tap("Security");
      await tap("End");
      await tap("My training");
      const said = heard(), reads = server.sent(SECURITY).length;
      held.resolve({ status: 404, body: { detail } });
      await wait(400);
      expect(said()).toEqual([`oops: Not ended: ${words}`]);
      expect(server.sent(SECURITY)).toHaveLength(reads);
    });

  test("End that went through on a page left: what it said before (a status)", async () => {
    const held = deferred();
    await employee({ [END]: () => held.promise });
    await tap("Security");
    await tap("End");
    await tap("My training");
    const said = heard();
    held.resolve({ body: { status: "ended" } });
    await wait(400);
    expect(said()).toEqual(["say: That sign-in has ended."]);
  });
});
