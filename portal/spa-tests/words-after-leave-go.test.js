// Phase 8, the small re-review's S-1 (security) = C-1 (code), with the manager's N1805: since N1512 no toast goes by
// a clock - and what a change did, said after its account had left the tab (C-3: the change's re-read met the end, the
// other account, a Sign out or a link page), stayed on the screen that follows (N1751, as it should), then through
// "Sign in again" and onto the NEXT account's pages: the reset's words name an employee's address ("Two-step sign-in
// was reset for ann@example.test ..."). Now those words are still said on the screen that follows - where the person
// who made the change is - and they GO when the tab moves on: a sign-in begun (every way to a sign-in form from a
// screen that is not one - "Sign in again", the card's "Sign in", the end screen's "Forgot password?", a link page's
// "Go to sign in" and the sign-in form after its "Save my password"), an account entering ("I'm an employee", "I'm an
// administrator", "Continue as that account", "Try again"; a sign-in that goes through). And words whose re-read
// answers only once the next account is shown are not said at all: no words of one account are on screen under the
// next. The sign-in forms' own tabs are no way on: what an emailed link's request said for a form left (item 16 (a))
// stays across them. Since N1817 (the security review's S56b-2 - it narrows N1805) those words are said ONLY on the end
// screen the server's end drew ("You are signed out"): after a Sign out, on a link page, on "Signed in to another
// account", on the card "Your sign-in could not be checked" and on a sign-in's steps they are not said at all - the
// tests of those screens below say so now (words-on-end-screen-only.test.js holds the rule).
import { buttonsIn, deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
  withF8 } from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const UNTIL = "2026-12-05T17:00:00Z";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OTHER = { id: "pa-2", email: "eve@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { id: "m1", key: "remediation-usb", title: "USB safety", kind: "remediation", level: 1,
                 questions: 3, min_seconds: 60, active: true };
const POLICY = { id: "p1", title: "Acceptable use", version: "1.0", acks: 0, of_users: 1,
                 triggers_remediation: false, active: true, file_name: null };
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const EMP_SESSION = "GET /api/portal/auth/session";
const RE_READ = "GET /api/portal/admin/employees/u1";
const REVIEW = "GET /api/portal/admin/activity/review";
const AT = "2026-12-05T08:15:00+00:00";
const ENTRY = { id: "e1", account: "ann@example.test", kind: "new_device", high: false, browser: "Firefox",
                network: "203.0.113.0/24", at: AT, count: 1, reviewed_at: null, reviewed_by: null, note: null,
                country: null, allowances: [] };
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [ANN] }, [RE_READ]: { body: ANN },
  "GET /api/portal/admin/modules": { body: [MODULE] }, "GET /api/portal/admin/policies": { body: [POLICY] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://hooks.example.test/x",
                                                   auth_header_name: "", auth_header_set: false,
                                                   system_label: "Jira" } },
  "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.example.test", pa_tenant_id: "t1",
                                              pa_service_token_set: true, onboarding_floor: 30,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [] } },
  "GET /api/portal/admin/activity": { body: [] },
  [REVIEW]: { body: { entries: [ENTRY], time_zone: null } },
  "POST /api/portal/admin/auth/logout": { status: 204 },
  "POST /api/portal/admin/employees/u1/reset-two-step": { body: { id: "u1", email: ANN.email, two_step: false } },
};
const EMP_POLICY = { id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>", file_name: null,
                     acknowledged: false, acknowledged_at: null };
const SECURITY = "GET /api/portal/security";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [], sign_ins: [], events: [], wrong_passwords: [],
};
const EMP_READS = {
  ...employeePages({ unacked_policies: 1 }),
  "GET /api/portal/policies": { body: [EMP_POLICY] },
  [SECURITY]: { body: LISTS },
  "POST /api/portal/auth/logout": { status: 204 },
};
const RESET_WORDS = "Two-step sign-in was reset for ann@example.test - their sign-ins have ended, and they set it up "
  + "again at their next sign-in.";
const INSPECT = "POST /api/portal/account/link/inspect";
const COMPLETE = "POST /api/portal/account/link/complete";
const EMP_OUT = "POST /api/portal/auth/logout";
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  window.location.hash = "";
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => text($("view").querySelector("h1"));
const shownWords = () => [...$("toasts").querySelectorAll(".toast")].map((t) => t.querySelector("span").textContent);
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
const tap = (label, root = $("view")) => press(buttonsIn(root).find((b) => text(b) === label || text(b)
  .startsWith(`${label},`)));
// the start page's choices ("I'm an employee", "I'm an administrator") - each a button named by its title
const choose = (kind) => press($(kind === "employee" ? "choose-emp-t" : "choose-adm-t").closest("button"));
const submit = (root) => root.querySelector("form").dispatchEvent(new Event("submit", { cancelable: true,
                                                                                      bubbles: true }));
const viewAnn = () => press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
// the words of what the change did: on the stack, and the region's - each here the first toast since the tab moved on:
// heard with how to reach its Dismiss (A56-2, N1959)
function wordsShown(words) {
  expect(shownWords()).toEqual([words]);
  expect(region("toast")).toBe(withF8(words));
}
// none of them anywhere: not on the stack, not in the region a screen reader hears
function wordsGone() {
  expect(shownWords()).toEqual([]);
  expect(region("toast")).toBe("");
}

async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...READS, ...EMP_READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  expect(h1()).toBe("Overview");
}
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...EMP_READS, ...READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(h1()).toBe("My training");
}
// the reset of Ann's two-step sign-in goes through; its page is read again with `again`
async function reset(again) {
  await tap("Employees");
  await viewAnn();
  server.on(RE_READ, again);
  await tap("Reset two-step sign-in");
  $("rc").value = "123456";
  $("rc").focus();
  submit($("reset-dlg"));
}
// ... its re-read held while the tab moves to another screen (`leave`), then answered: the words come there (N1805)
async function resetThenLeave(leave) {
  const held = deferred();
  await reset(() => held.promise);
  await wait(200);
  await leave();
  held.resolve({ body: { ...ANN, two_step: false } });
  await wait(400);
}
const signOut = () => press($("logoutBtn"));

describe("what a change did, said after its account left, goes when the tab moves on (S56-1 = C56-1, N1805) - and is "
  + "said only on the end screen (N1817)", () => {
  test("the end screen: said there - and gone with \"Sign in again\"", async () => {
    await admin();
    await reset(signedOut("idle", "Ended for idling."));
    await wait(400);
    expect(h1()).toBe("You are signed out");
    wordsShown(RESET_WORDS);
    await wait(10 * 60_000);                       // it stays there (N1751): no clock
    wordsShown(RESET_WORDS);
    await tap("Sign in again");
    expect(h1()).toBe("Administrator sign in");
    wordsGone();
  });

  test("another account: not said there (N1817) - nor after \"Continue as that account\", before or after its check",
    async () => {
      await admin();
      await reset({ status: 409, body: { detail: "This browser is now signed in to another account.",
                                         code: "other_account" } });
      await wait(400);
      expect(h1()).toBe("Signed in to another account");
      wordsGone();
      const check = deferred();
      server.on(ADM_SESSION, () => check.promise);
      await tap("Continue as that account");
      wordsGone();
      check.resolve(session(OTHER)());
      await wait(400);
      expect(h1()).toBe("Overview");
      wordsGone();
    });

  test("Sign out with the change's re-read on its way: not said on the start page (N1817) - nor after \"I'm an "
    + "employee\"", async () => {
      await admin({ [EMP_SESSION]: signedOut() });
      await resetThenLeave(signOut);
      expect(h1()).toBe("How would you like to continue?");
      wordsGone();
      await choose("employee");
      expect(h1()).toBe("Sign in");
      wordsGone();
    });

  test("... nor after \"I'm an administrator\"", async () => {
    await admin();
    await resetThenLeave(signOut);
    wordsGone();
    server.on(ADM_SESSION, signedOut());
    await choose("admin");
    expect(h1()).toBe("Administrator sign in");
    wordsGone();
  });

  test.each([["Sign in", "Administrator sign in"], ["Try again", "Overview"]])(
    "the card \"Your sign-in could not be checked\": not said there (N1817) - nor after \"%s\"", async (way, next) => {
      await admin();
      await resetThenLeave(async () => {
        await signOut();
        server.on(ADM_SESSION, BUSY);
        await choose("admin");
        expect(h1()).toBe("Your sign-in could not be checked");
      });
      expect(h1()).toBe("Your sign-in could not be checked");
      wordsGone();
      server.on(ADM_SESSION, session(ADMIN));
      await tap(way);
      expect(h1()).toBe(next);
      wordsGone();
    });

  test("a sign-in's steps: the words do not come on the sign-in form (N1817) - nor when the account is shown",
    async () => {
      await admin({ "POST /api/portal/admin/auth/login": { body: { admin: OTHER, signed_in_until: UNTIL } } });
      await resetThenLeave(async () => {
        await signOut();
        server.on(ADM_SESSION, signedOut());
        await choose("admin");
        expect(h1()).toBe("Administrator sign in");
      });
      expect(h1()).toBe("Administrator sign in");
      wordsGone();
      server.on(ADM_SESSION, session(OTHER));
      $("ae").value = OTHER.email;
      $("ap").value = "a long passphrase";
      $("ac").value = "123456";
      submit($("view"));
      await wait(400);
      expect(h1()).toBe("Overview");
      wordsGone();
    });

  test("the end screen's \"Forgot password?\" (a sign-in elsewhere): the words go - a sign-in begun", async () => {
    await employee({ "POST /api/portal/policies/p1/ack": { body: { status: "acknowledged" } } });
    await tap("Policies");
    server.on("GET /api/portal/me", signedOut("signed_in_elsewhere", "You signed in somewhere else."));
    await tap("I have read and agree");
    await wait(400);
    expect(h1()).toBe("You are signed out");
    wordsShown("Policy acknowledged.");
    await tap("Forgot password?");
    expect(h1()).toBe("Forgot your password?");
    wordsGone();
  });

  test("a link page whose link cannot be used: not said over it (N1817) - nor after \"Go to sign in\"", async () => {
    await admin({ [INSPECT]: { status: 400, body: { detail: "This link has expired." } } });
    await resetThenLeave(async () => {
      window.location.hash = "#link=tok-123";
      await wait(200);
      expect(h1()).toBe("This link cannot be used");
    });
    expect(h1()).toBe("This link cannot be used");
    wordsGone();
    await tap("Go to sign in");
    expect(h1()).toBe("Sign in");
    wordsGone();
  });

  test("a link page's \"Save my password\": not said over it (N1817) - nor on the sign-in form that follows",
    async () => {
    await admin({ [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } },
                  [COMPLETE]: { body: { email: "bob@example.test" } }, [EMP_OUT]: { body: { status: "signed_out" } } });
    await resetThenLeave(async () => {
      window.location.hash = "#link=tok-123";
      await wait(200);
    });
    wordsGone();
    $("np1").value = "a new long passphrase";
    $("np2").value = "a new long passphrase";
    submit($("view"));
    await wait(400);
    expect(h1()).toBe("Sign in");
    expect(region("say")).toBe("Your password is set - sign in with it.");
    wordsGone();
  });
});

// Each change of an administrator's whose words come after its account left (C-3): how its page is reached, how it is
// pressed, its route and answer, its words, the read that draws its page again (held across the leave)
const ADMIN_CHANGES = [
  ["Retire (a policy)", () => tap("Policies"), () => tap("Retire"), "DELETE /api/portal/admin/policies/p1", {},
   "Policy retired.", "GET /api/portal/admin/policies"],
  ["Assign", async () => { await tap("Employees"); await viewAnn(); }, () => tap("Assign"),
   "POST /api/portal/admin/employees/u1/assign", { status: "assigned" }, "Module assigned.", RE_READ],
  ["Run sync", async () => {}, () => press($("view").querySelector('[data-act="Adm.sync"]')),
   "POST /api/portal/admin/sync", { synced: 1, changed: 0, not_on_roster: 0, unreachable: 0 },
   "Synced 1 employees, 0 change(s).", "GET /api/portal/admin/overview"],
  ["Send test ticket", () => tap("Ticketing"), () => tap("Send test ticket"),
   "POST /api/portal/admin/ticket-config/test", { ok: true }, "Test ticket sent.", "GET /api/portal/admin/ticket-config"],
];
// ... and an employee's
const EMPLOYEE_CHANGES = [
  ["I have read and agree", () => tap("Policies"), () => tap("I have read and agree"),
   "POST /api/portal/policies/p1/ack", { status: "acknowledged" }, "Policy acknowledged.", "GET /api/portal/me"],
  ["End on the Security page", () => tap("Security"), () => tap("End"), "POST /api/portal/security/sessions/s2/end",
   {}, "That sign-in has ended.", SECURITY],
  ["End on the Security page, gone meanwhile (404)", () => tap("Security"), () => tap("End"),
   "POST /api/portal/security/sessions/s2/end", { status: 404, body: { detail: "That sign-in had already ended." } },
   "That sign-in had already ended.", SECURITY],
];
const answerOf = (answer) => ("status" in answer && typeof answer.status === "number" ? answer : { body: answer });

describe("words whose re-read answers once the next account is shown are not said at all - never under the next",
  () => {
    // the next account: an employee signs in after the administrator signed out (and the other way round)
    async function nextEmployee() {
      await signOut();
      await choose("employee");
      expect(h1()).toBe("My training");
    }
    async function nextAdministrator() {
      await signOut();
      server.on(ADM_SESSION, session(ADMIN));
      await choose("admin");
      expect(h1()).toBe("Overview");
    }

    test.each(ADMIN_CHANGES)("an administrator's %s", async (_, go, act, key, answer, _words, read) => {
      await admin({ [key]: answerOf(answer), [EMP_SESSION]: session() });
      await go();
      const held = deferred();
      server.on(read, () => held.promise);
      await act();
      await wait(200);
      await nextEmployee();
      held.resolve({ body: {} });
      await wait(400);
      expect(h1()).toBe("My training");
      wordsGone();
    });

    test("an administrator's reset of an employee's two-step sign-in", async () => {
      await admin({ [EMP_SESSION]: session() });
      await resetThenLeave(nextEmployee);
      expect(h1()).toBe("My training");
      wordsGone();
    });

    test("an administrator's Mark reviewed (the Activity page's changes)", async () => {
      const held = deferred();
      await admin({ [REVIEW]: [{ body: { entries: [ENTRY], time_zone: null } }, () => held.promise],
                    "POST /api/portal/admin/activity/review/e1/reviewed": { body: { status: "reviewed" } },
                    [EMP_SESSION]: session() });
      await tap("Activity");
      await tap("Mark reviewed");
      submit($("review-dlg"));
      await wait(200);
      await nextEmployee();
      held.resolve({ body: { entries: [], time_zone: null } });
      await wait(400);
      expect(h1()).toBe("My training");
      wordsGone();
    });

    test.each(EMPLOYEE_CHANGES)("an employee's %s", async (_, go, act, key, answer, _words, read) => {
      await employee({ [key]: answerOf(answer) });
      await go();
      const held = deferred();
      server.on(read, () => held.promise);
      await act();
      await wait(200);
      await nextAdministrator();
      held.resolve({ body: read === SECURITY ? LISTS : {} });
      await wait(400);
      expect(h1()).toBe("Overview");
      wordsGone();
    });

    // the screen that follows a Sign out, nobody entered yet: not said there either (N1817 - logout()'s own rule,
    // N1751: the next person at this computer is not shown what this account did) - the same changes
    test.each(ADMIN_CHANGES)("an administrator's %s answered on the start page: not said there (N1817)",
      async (_, go, act, key, answer, _words, read) => {
        await admin({ [key]: answerOf(answer) });
        await go();
        const held = deferred();
        server.on(read, () => held.promise);
        await act();
        await wait(200);
        await signOut();
        held.resolve({ body: {} });
        await wait(400);
        expect(h1()).toBe("How would you like to continue?");
        wordsGone();
      });

    test.each(EMPLOYEE_CHANGES)("an employee's %s answered on the start page: not said there (N1817)",
      async (_, go, act, key, answer, _words, read) => {
        await employee({ [key]: answerOf(answer) });
        await go();
        const held = deferred();
        server.on(read, () => held.promise);
        await act();
        await wait(200);
        await signOut();
        held.resolve({ body: read === SECURITY ? LISTS : {} });
        await wait(400);
        expect(h1()).toBe("How would you like to continue?");
        wordsGone();
      });
  });

describe("the sign-in forms' own tabs are no way on (item 16 (a) holds)", () => {
  test("what an emailed link's request said for a form left stays across Sign in, Create account, Forgot password "
    + "and Back to sign in", async () => {
    const held = deferred();
    server = portalServer({ [EMP_SESSION]: signedOut(), "POST /api/portal/auth/register": () => held.promise });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await tap("Create account");
    $("re").value = "ann@example.test";
    submit($("view"));
    await wait(200);
    await tap("Sign in");
    const sent = "If ann@example.test is on the staff list, a link is on its way.";
    held.resolve({ body: { message: sent } });
    await wait(400);
    wordsShown(sent);
    await tap("Create account");
    await tap("Sign in");
    await tap("Forgot password?");
    await tap("Back to sign in");
    expect(h1()).toBe("Sign in");
    wordsShown(sent);
  });
});
