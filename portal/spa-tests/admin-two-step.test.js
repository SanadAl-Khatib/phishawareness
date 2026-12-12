// The administrator's side of employees' two-step sign-in (Phase 6c step 7):
// who has it set up, the reset of a lost one - an organisation administrator
// only, behind a code of the ADMINISTRATOR's own authenticator, which
// PhishAwareness checks (P2) - in a native <dialog> (P7), and the read-only
// Activity list of what happened to employees' accounts.
import {
  MIN, NETWORK, authenticator, deferred, loadPortal, portalServer, pressEscape, region, session, signedOut,
  unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LIST = "GET /api/portal/admin/employees";
const DETAIL = "GET /api/portal/admin/employees/e1";
const RESET = "POST /api/portal/admin/employees/e1/reset-two-step";
const ACTIVITY = "GET /api/portal/admin/activity";
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
const OPERATOR = { ...BOSS, id: "pa-2", email: "op@acme.test", role: "operator" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ANN = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance", job_title: "Clerk",
              status: "active", hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false,
              onboarded: true, two_step: true, assignments: [] };
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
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

const button = (text, root = document) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
const tap = async (text, root) => {
  const b = button(text, root);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();                                       // as a real click does
  b.click();
  await wait(200);
};
const dlg = () => document.getElementById("reset-dlg");
const code = () => document.getElementById("rc");
function submitReset(value) {
  code().value = value;
  code().focus();
  dlg().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

async function signedIn(admin = BOSS, routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(admin), "GET /api/portal/admin/overview": OVERVIEW,
                          [LIST]: { body: [ANN, { ...ANN, id: "e2", email: "bo@example.test", two_step: false }] },
                          [DETAIL]: { body: ANN }, "GET /api/portal/admin/modules": { body: [] },
                          // the Activity page's review list (Phase 7a) - its own tests: activity-review.test.js
                          "GET /api/portal/admin/activity/review": { body: { entries: [] } }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function detail(admin, routes) {
  await signedIn(admin, routes);
  await tap("Employees");
  await tap("View", document.querySelector("#admbody tbody tr"));
}

describe("the administrator's pages", () => {
  test("are buttons - the one shown is marked; an organisation administrator also has Activity", async () => {
    await signedIn();
    const tabs = [...document.querySelectorAll("#sideNav button")];
    expect(tabs.map((b) => b.textContent.trim())).toEqual(
      ["Overview", "Employees", "Policies", "Modules", "Ticketing", "Settings", "Activity"]);
    expect(tabs.map((b) => b.getAttribute("aria-current"))).toEqual(["page", null, null, null, null, null, null]);
    expect(tabs.every((b) => b.type === "button")).toBe(true);
    await tap("Employees");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));   // the new page's h1 (N706)
    expect(button("Employees", document.getElementById("sideNav")).getAttribute("aria-current")).toBe("page");
  });

  test("an old message does not follow the administrator to the next page (as the employee's - re-review A7)", async () => {
    await detail(BOSS, { [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } },
                         [DETAIL]: [{ body: ANN }, { body: { ...ANN, two_step: false } }],
                         [ACTIVITY]: { body: [] } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(region("say")).toContain("Two-step sign-in was reset");
    await tap("Activity");
    expect(region("say")).toBe("");
  });

  test("an operator has no Activity page", async () => {
    await signedIn(OPERATOR);
    const tabs = [...document.querySelectorAll("#sideNav button")].map((b) => b.textContent.trim());
    expect(tabs).toEqual(["Overview", "Employees", "Policies", "Modules"]);
  });
});

describe("who has two-step sign-in", () => {
  test("the employees list says it for each", async () => {
    await signedIn();
    await tap("Employees");
    const heads = [...document.querySelectorAll("#admbody thead th")].map((th) => th.textContent);
    expect(heads).toContain("Two-step sign-in");
    const rows = [...document.querySelectorAll("#admbody tbody tr")];
    const col = heads.indexOf("Two-step sign-in");
    expect(rows.map((r) => r.children[col].textContent)).toEqual(["Set up", "Not set up"]);
  });

  test("an employee's page says it - with the reset for an organisation administrator", async () => {
    await detail();
    expect(document.getElementById("emp-two-step").textContent).toBe("Set up");
    expect(button("Reset two-step sign-in")).toBeTruthy();
  });

  test("no reset for an operator", async () => {
    await detail(OPERATOR);
    expect(document.getElementById("emp-two-step").textContent).toBe("Set up");
    expect(button("Reset two-step sign-in")).toBeUndefined();
  });

  test("no reset for an employee who has none set up", async () => {
    await detail(BOSS, { [DETAIL]: { body: { ...ANN, two_step: false } } });
    expect(document.getElementById("emp-two-step").textContent).toBe("Not set up");
    expect(button("Reset two-step sign-in")).toBeUndefined();
  });

  test("no reset of an account with the administrator's own address (P3)", async () => {
    await detail(BOSS, { [DETAIL]: { body: { ...ANN, email: "Boss@Acme.test" } } });
    expect(button("Reset two-step sign-in")).toBeUndefined();
  });
});

describe("resetting an employee's two-step sign-in", () => {
  test("asks in a modal dialog for the administrator's own code - the focus in the field", async () => {
    await detail();
    await tap("Reset two-step sign-in");
    expect(dlg().open).toBe(true);
    expect(document.getElementById(dlg().getAttribute("aria-labelledby")).textContent)
      .toBe("Reset two-step sign-in for ann@example.test?");
    expect(document.getElementById(dlg().getAttribute("aria-describedby")).textContent)
      .toContain("can no longer use their authenticator app or recovery codes, and is signed out everywhere");
    expect(document.querySelector('label[for="rc"]').textContent).toBe("Code from your own authenticator app");
    expect(document.getElementById("rc-hint").textContent).toBe("It proves that it is you doing this - "
      + "PhishAwareness checks it. A recovery code does not work here.");
    expect(code().getAttribute("aria-describedby")).toBe("rc-hint rc-error");
    expect(code().getAttribute("autocomplete")).toBe("one-time-code");
    expect(document.activeElement).toBe(code());
  });

  test("a right code: reset - the dialog goes, the page says so and shows it", async () => {
    await detail(BOSS, { [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } },
                         [DETAIL]: [{ body: ANN }, { body: { ...ANN, two_step: false } }] });
    await tap("Reset two-step sign-in");
    await submitReset(" 123 456 ");
    const [sent] = server.sent(RESET);
    expect(sent.json()).toEqual({ code: " 123 456 " });
    expect(sent.headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(sent.headers["X-Portal-As"]).toBe("pa-1");
    expect(dlg().open).toBe(false);
    expect(document.getElementById("emp-two-step").textContent).toBe("Not set up");
    expect(button("Reset two-step sign-in", document.getElementById("admbody"))).toBeUndefined();
    expect(document.activeElement).toBe(document.querySelector("#admbody h1"));
    expect(region("say")).toBe("Two-step sign-in was reset for ann@example.test - their sign-ins have ended, "
      + "and they set it up again at their next sign-in.");
  });

  // The reset was made - and the page read again after it did not come (6c
  // review C5): it said success whatever that read did - over the signed-out
  // screen too, and with "Set up" and the reset button left for a second one.
  // Since item 6 (N1011) the success and the failed read are ONE alert, the success first - say() keeps one line.
  test("made, but the page not read again: it says Not set up, the button goes - and the success is said, then the "
    + "failed read", async () => {
    await detail(BOSS, { [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } },
                         [DETAIL]: [{ body: ANN }, { status: 503, body: { detail: "The server is busy - try again in a moment." } }] });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(dlg().open).toBe(false);
    expect(document.getElementById("emp-two-step").textContent).toBe("Not set up");
    expect(button("Reset two-step sign-in", document.getElementById("admbody"))).toBeUndefined();
    expect(document.activeElement).toBe(document.querySelector("#admbody h1"));
    expect(region("oops")).toBe("Two-step sign-in was reset for ann@example.test - their sign-ins have ended, "
      + "and they set it up again at their next sign-in. The employee's page could not be loaded again: "
      + "The server is busy - try again in a moment.");
    expect(region("say")).toBe("");
    page.Adm.askReset("e1");                                    // no second reset of the same
    expect(dlg().open).toBe(false);
  });

  test("made, and the page read again: it shows what the server says - not the page's own guess", async () => {
    // set up again at once (their next sign-in came first): the server's word stands
    await detail(BOSS, { [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } },
                         [DETAIL]: [{ body: ANN }, { body: ANN }] });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(document.getElementById("emp-two-step").textContent).toBe("Set up");
    expect(button("Reset two-step sign-in", document.getElementById("admbody"))).toBeDefined();
  });

  test("made, and the session ended before the page was read again: the signed-out screen, nothing said over it", async () => {
    await detail(BOSS, { [RESET]: { body: { id: "e1", email: ANN.email, two_step: false } },
                         [DETAIL]: [{ body: ANN }, signedOut("signed_out", "You were signed out.")],
                         "POST /api/portal/admin/auth/logout": { status: 204 } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(region("oops")).toBe("You were signed out.");
    expect(region("say")).toBe("");
  });

  test("a wrong code is said inside the dialog (the page behind it is inert) and emptied", async () => {
    await detail(BOSS, { [RESET]: { status: 403, body: { detail: WRONG, code: "wrong_code" } } });
    await tap("Reset two-step sign-in");
    await submitReset("000000");
    expect(dlg().open).toBe(true);
    expect(document.getElementById("rc-error").textContent).toBe(WRONG);
    expect(code().getAttribute("aria-invalid")).toBe("true");
    expect(code().value).toBe("");
    const alert = document.getElementById("reset-err");
    expect(dlg().contains(alert)).toBe(true);
    expect(alert.getAttribute("role")).toBe("alert");
    expect(alert.textContent).toBe(WRONG);
    expect(alert.classList.contains("sr-only")).toBe(true);        // seen at the field: heard, not seen twice (A3)
    expect(document.activeElement).toBe(code());
  });

  test("a locked account: from when the administrator's codes are checked again", async () => {
    await detail(BOSS, { [RESET]: { status: 429, body: { detail: LOCKED, code: "locked",
                                                          until: "2026-10-10T09:15:00+00:00" } } });
    await tap("Reset two-step sign-in");
    await submitReset("000000");
    expect(document.getElementById("reset-err").textContent).toBe(`${LOCKED} Try again after 09:15.`);
    expect(document.getElementById("reset-err").classList.contains("sr-only")).toBe(false);   // seen here (A3)
    expect(document.getElementById("rc-error").textContent).toBe("");                        // not about what was typed (A3)
    expect(code().hasAttribute("aria-invalid")).toBe(false);
    expect(document.activeElement).toBe(code());
  });

  test("any other refusal is said as the server says it", async () => {
    const own = "This is your own address - your two-step sign-in is reset by another administrator, never by yourself.";
    await detail(BOSS, { [RESET]: { status: 403, body: { detail: own } } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(document.getElementById("reset-err").textContent).toBe(own);
    expect(document.getElementById("rc-error").textContent).toBe("");                        // not about what was typed (A3)
    expect(code().hasAttribute("aria-invalid")).toBe(false);
    expect(code().value).toBe("123456");
  });

  // PhishAwareness may have used the code before the answer was lost (review
  // S2 / FX4): the same code again would be a replay, counted as a wrong one
  // on the administrator's own account - the field is emptied for a new one.
  test("busy or PhishAwareness not answering: the server's sentence, the field emptied for a new code", async () => {
    const busy = "PhishAwareness did not answer, so nothing was reset. Try again in a moment with a new code - "
      + "the one you typed may have been used.";
    await detail(BOSS, { [RESET]: { status: 503, body: { detail: busy } } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(document.getElementById("reset-err").textContent).toBe(busy);
    expect(document.getElementById("rc-error").textContent).toBe("");                        // not about what was typed (A3)
    expect(code().hasAttribute("aria-invalid")).toBe(false);
    expect(code().value).toBe("");
    expect(dlg().open).toBe(true);
  });

  test("no answer from the portal at all: a new code is asked for, the field emptied", async () => {
    await detail(BOSS, { [RESET]: NETWORK });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(document.getElementById("reset-err").textContent).toBe("The portal did not answer - try again with a "
      + "new code: the one you typed may have been used.");
    expect(code().value).toBe("");
    expect(document.getElementById("rc-error").textContent).toBe("");                        // not about what was typed (A3)
    expect(code().hasAttribute("aria-invalid")).toBe(false);
  });

  test("a wrong code, then a lock: the field's error goes - the lock is not about what was typed (A3)", async () => {
    await detail(BOSS, { [RESET]: [{ status: 403, body: { detail: WRONG, code: "wrong_code" } },
                                   { status: 429, body: { detail: LOCKED, code: "locked" } }] });
    await tap("Reset two-step sign-in");
    await submitReset("000000");
    expect(document.getElementById("rc-error").textContent).toBe(WRONG);
    await submitReset("111111");
    expect(document.getElementById("rc-error").textContent).toBe("");                        // not about what was typed (A3)
    expect(code().hasAttribute("aria-invalid")).toBe(false);
    expect(document.getElementById("reset-err").textContent).toBe(LOCKED);
    expect(document.getElementById("reset-err").classList.contains("sr-only")).toBe(false);
  });

  test("a refusal said twice is announced twice: the region is emptied first", async () => {
    await detail(BOSS, { [RESET]: { status: 403, body: { detail: WRONG, code: "wrong_code" } } });
    await tap("Reset two-step sign-in");
    await submitReset("000000");
    code().value = "111111";
    dlg().querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    await wait(50);
    expect(document.getElementById("reset-err").textContent).toBe("");
    await wait(100);
    expect(document.getElementById("reset-err").textContent).toBe(WRONG);
  });

  test("Cancel - and Escape - close it, the focus back on the reset button", async () => {
    await detail();
    await tap("Reset two-step sign-in");
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Reset two-step sign-in"));
    await tap("Reset two-step sign-in");
    expect(code().value).toBe("");                          // a fresh form each time
    pressEscape();
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Reset two-step sign-in"));
  });

  test("while the code is being checked, neither Cancel nor Escape closes it", async () => {
    let answer;
    await detail(BOSS, { [RESET]: () => new Promise((r) => { answer = r; }) });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    pressEscape();
    expect(dlg().open).toBe(true);
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(true);
    answer({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await wait(200);
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(false);
  });

  test("while the code is being checked: said in the dialog; Escape and Cancel say to wait (A4)", async () => {
    let answer;
    await detail(BOSS, { [RESET]: () => new Promise((r) => { answer = r; }) });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    const status = document.getElementById("reset-status");
    expect(dlg().contains(status)).toBe(true);
    expect(status.getAttribute("role")).toBe("status");
    expect(status.textContent).toBe("Checking your code...");
    await tap("Cancel", dlg());                           // a click reaches it: said, not swallowed (RR1)
    expect(dlg().open).toBe(true);
    expect(status.textContent).toBe("Wait a moment - your code is being checked.");
    expect(region("say")).toBe("");                     // the page behind the dialog is inert
    pressEscape();
    await wait(200);
    expect(dlg().open).toBe(true);
    expect(status.textContent).toBe("Wait a moment - your code is being checked.");
    answer({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await wait(200);
    expect(status.textContent).toBe("");
  });

  test("\"Still there?\" above the reset dialog: what is said goes to the dialog on top (A5)", async () => {
    let answer;
    await detail(BOSS, { [ADM_SESSION]: session({ ...BOSS, idleMin: 4 }),
                         "POST /api/portal/admin/auth/session/keepalive": [NETWORK, session({ ...BOSS, idleMin: 30 })],
                         [RESET]: () => new Promise((r) => { answer = r; }) });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    await wait(3 * MIN);                                  // the idle end is near: "Still there?" opens above
    const still = document.getElementById("still");
    expect(still.open).toBe(true);
    answer({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await wait(200);
    expect(document.getElementById("still-err").textContent).toBe(WRONG);   // heard where it can be
    expect(document.getElementById("reset-err").textContent).toBe("");      // not in the dialog beneath
    expect(document.getElementById("rc-error").textContent).toBe(WRONG);    // seen there once back
    await tap("Stay signed in", still);                   // not heard: said in "Still there?" - and seen
    expect(document.getElementById("still-err").textContent).toBe('The portal did not answer. Choose "Stay signed in" again.');
    expect(document.getElementById("still-err").classList.contains("sr-only")).toBe(false);
    await tap("Stay signed in", still);
    expect(still.open).toBe(false);
    expect(document.getElementById("reset-status").textContent).toBe("You are still signed in.");
    expect(region("say")).toBe("");                     // the page is still behind the reset dialog
  });

  test("a session that ended meanwhile: the dialog goes, the signed-out screen shows - nothing said over it", async () => {
    const where = { at: "2026-10-10T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" };
    await detail(BOSS, { [RESET]: signedOut("signed_in_elsewhere",
                                            "You were signed out because this account signed in somewhere else.", where),
                         "POST /api/portal/admin/auth/logout": { status: 204 } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(dlg().open).toBe(false);
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
    expect(region("oops")).toContain("That sign-in was at");
  });

  test("another account in this browser meanwhile: the dialog goes with the screen behind it", async () => {
    await detail(BOSS, { [RESET]: { status: 409, body: { detail: "Another account.", code: "other_account" } } });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    expect(dlg().open).toBe(false);
    expect(document.querySelector("#view h1").textContent).toBe("Signed in to another account");
  });
});

describe("the Activity list", () => {
  const ROWS = [
    { at: "2026-10-10T08:50:00+00:00", action: "reset_two_step", actor_email: "boss@acme.test",
      subject_email: "ann@example.test", detail: { had_two_step: true, sessions_ended: 2 } },
    { at: "2026-10-10T08:40:00+00:00", action: "two_step_locked", actor_email: "ann@example.test",
      subject_email: "ann@example.test", detail: { at: "sign_in", until: "2026-10-10T08:55:00+00:00" } },
    { at: "2026-10-10T08:30:00+00:00", action: "recovery_code_used", actor_email: "bo@example.test",
      subject_email: "bo@example.test", detail: { left: 7 } },
    { at: "2026-10-10T08:20:00+00:00", action: "something_new", actor_email: "bo@example.test",
      subject_email: "bo@example.test", detail: null },
    { at: "2026-10-10T08:10:00+00:00", action: "recovery_code_used", actor_email: "bo@example.test",
      subject_email: "bo@example.test", detail: { at: "replace", left: 6 } },
    { at: "2026-10-09T23:30:00+00:00", action: "two_step_locked", actor_email: "bo@example.test",
      subject_email: "bo@example.test", detail: { at: "sign_in", until: "2026-10-10T23:30:00+00:00" } },
  ];

  test("shows what happened to employees' accounts, newest first, in words", async () => {
    await signedIn(BOSS, { [ACTIVITY]: { body: ROWS } });
    await tap("Activity");
    expect(document.querySelector("#admbody h1").textContent).toBe("Activity");
    const heads = [...document.querySelectorAll("#admbody thead th")].map((th) => th.textContent);
    expect(heads).toEqual(["When", "Account", "What happened", "By"]);
    const cells = [...document.querySelectorAll("#admbody tbody tr")].map((r) => [...r.children].map((c) => c.textContent));
    expect(cells[0][0]).toContain("10 October 2026");
    expect(cells[0][0]).toContain("08:50");
    expect(cells[0].slice(1)).toEqual(["ann@example.test", "Two-step sign-in reset - 2 sign-ins ended", "boss@acme.test"]);
    expect(cells[1][2]).toMatch(/^Codes not checked for a while after too many wrong codes - until 08:55$/);
    expect(cells[1][3]).toBe("the employee");
    expect(cells[2][2]).toBe("Signed in with a recovery code - 7 left");
    expect(cells[3][2]).toBe("something_new");
    expect(cells[4][2]).toBe("Used a recovery code to begin changing the authenticator app - 6 left");
    // a lock that ends on another day than it began: the date too
    expect(cells[5][2]).toContain("until 10 October 2026");
    // the addresses break anywhere at 320 px (6c review FX12 / A1)
    const first = document.querySelector("#admbody tbody tr").children;
    expect([...first].map((c) => c.classList.contains("addr"))).toEqual([false, true, false, true]);
  });

  test("Phase 7a's entries are in words too - not the server's names for them (browser check, N118)", async () => {
    const row = (action, detail = null, actor = "ann@example.test") => ({
      at: "2026-10-30T19:54:00+00:00", action, actor_email: actor, subject_email: "ann@example.test", detail });
    await signedIn(BOSS, { [ACTIVITY]: { body: [
      row("session_ended_by_owner", { stage: "unfinished" }),
      row("device_forgotten"),
      row("wasnt_me", { sessions_ended: 2, devices_forgotten: 1, recovery_codes_cancelled: 9 }),
      row("network_code_refused", { network: "10.5.5.0/24" }),
      row("sign_in_reviewed", { kind: "wasnt_me", note: true }, "boss@acme.test"),
    ] } });
    await tap("Activity");
    const what = [...document.querySelectorAll("#admbody tbody tr")].map((r) => r.children[2].textContent);
    expect(what).toEqual([
      "Ended one of their sign-ins on the Security page",
      "Forgot a device on the Security page",
      "Said a sign-in wasn't them - every sign-in ended and the password stopped working",
      "A wrong code to go on from a new network",
      "Marked an entry of the review list reviewed",
    ]);
    const who = [...document.querySelectorAll("#admbody tbody tr")].map((r) => r.children[3].textContent);
    expect(who).toEqual(["the employee", "the employee", "the employee", "the employee", "boss@acme.test"]);
  });

  test("its table scrolls inside its own box - a region named by its heading that a keyboard can scroll (browser check, D3)", async () => {
    // at 320 px the table made the whole page wider, and the "Mark reviewed" dialog was then
    // centred off the screen (N119): the page stays as wide as the screen, the table scrolls
    await signedIn(BOSS, { [ACTIVITY]: { body: ROWS } });
    await tap("Activity");
    const box = document.querySelector("#admbody table").parentElement;
    expect(box.classList.contains("table-scroll")).toBe(true);
    expect(box.getAttribute("role")).toBe("region");
    expect(box.getAttribute("tabindex")).toBe("0");
    const name = document.getElementById(box.getAttribute("aria-labelledby"));
    expect(name && name.tagName).toBe("H2");
    expect(name.textContent).toBe("What happened");
  });

  test("nothing yet: says so", async () => {
    await signedIn(BOSS, { [ACTIVITY]: { body: [] } });
    await tap("Activity");
    expect(document.querySelector("#admbody").textContent).toContain("Nothing has happened to employees' accounts yet.");
  });

  test("a list that could not be loaded: said, with a way to try again", async () => {
    await signedIn(BOSS, { [ACTIVITY]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                                        { body: ROWS }] });
    await tap("Activity");
    expect(document.querySelector("#admbody h1").textContent).toBe("The activity could not be loaded");
    expect(document.activeElement).toBe(document.querySelector("#admbody h1"));
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
    await tap("Try again");
    expect(document.querySelector("#admbody h1").textContent).toBe("Activity");
    expect(document.activeElement).toBe(document.querySelector("#admbody h1"));
  });
});

// The reset paused for this network's code (Phase 7a, N125): the code that
// answered the pause - checked by PhishAwareness, as the reset's is - used the
// time step of the one typed for the reset, so the reset is not sent again and
// no wrong code is counted on the administrator's own account; the reset
// dialog says why, its field empty and focused for the next code.
// (authenticator(): a code IS its time step.)
describe("the reset paused for this network's code (N125)", () => {
  const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used "
    + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } };
  const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
    + "shows.";
  test("is not sent again: no wrong code counted; the dialog says why, the field empty and focused", async () => {
    const app = authenticator();
    const wrong = { status: 403, body: { detail: WRONG, code: "wrong_code" } };
    await detail(BOSS, {
      [RESET]: [PAUSED, (r) => (app.take(r.json().code) ? { body: { status: "reset" } } : wrong)],
      "POST /api/portal/admin/auth/session/confirm": (r) => (app.take(r.json().code) ? { body: { status: "ok" } }
                                                                                      : wrong),
    });
    await tap("Reset two-step sign-in");
    await submitReset("100");
    const asked = document.getElementById("confirm-dlg");
    expect(asked.open).toBe(true);
    const cc = document.getElementById("cc");
    // the code still on screen (step 100 - authenticator()): right for the network; six digits, as the
    // question sends only a complete code (A1)
    cc.value = "000100";
    cc.focus();
    cc.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(asked.open).toBe(false);
    expect(server.sent(RESET)).toHaveLength(1);
    expect(app.misses).toBe(0);
    expect(dlg().open).toBe(true);                   // the reset dialog stays
    expect(document.getElementById("reset-err").textContent).toBe(CODE_FIRST);
    expect(code().value).toBe("");
    expect(code().hasAttribute("aria-invalid")).toBe(false);
    expect(document.activeElement).toBe(code());
  });
});

// Escape the browser would not hold (Phase 7a, FX20): a second Escape in a row
// closed the reset dialog even while the code was being checked. The page
// cancels the Escape keydown itself - Escape is still Cancel when nothing is
// on its way; other keys are the field's.
describe("the reset dialog: Escape the browser would not hold (FX20)", () => {
  test("while the code is checked, a second Escape in a row leaves it open", async () => {
    const held = deferred();
    await detail(BOSS, { [RESET]: () => held.promise });
    await tap("Reset two-step sign-in");
    await submitReset("123456");
    pressEscape();
    pressEscape({ held: false });
    expect(dlg().open).toBe(true);
    held.resolve({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await wait(200);
    expect(document.getElementById("rc-error").textContent).toBe(WRONG);
  });

  test("with nothing on its way Escape is Cancel - another key is the field's", async () => {
    await detail(BOSS);
    await tap("Reset two-step sign-in");
    code().dispatchEvent(new KeyboardEvent("keydown", { key: "a", bubbles: true, cancelable: true }));
    expect(dlg().open).toBe(true);
    pressEscape({ held: false });
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Reset two-step sign-in"));
  });
});
