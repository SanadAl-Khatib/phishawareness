// Block on the portal's page (Phase 7b, N190, N192 - the console's N387 / N388): a request of a running
// sign-in from a network outside the organisation's trusted countries is refused - a 401
// `outside_country`, NOT an end: nothing is signed out, the server's sentence is said in ONE alert line
// until a request of this account goes through, and the next request from a trusted network simply
// works. A sign-in Block stops (403 `needs_approval`) has ended: back to its start, the server's sentence
// said. For employees AND the portal's administrators.
import {
  MIN, button, deferred, dialog, employeePages, loadPortal, portalServer, region, session, signedOut,
  unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const KEEP = "POST /api/portal/auth/session/keepalive";
const CONFIRM = "POST /api/portal/auth/session/confirm";
const LOGOUT = "POST /api/portal/auth/logout";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const OVERVIEW = "GET /api/portal/admin/overview";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const START = "POST /api/portal/auth/totp/start";
const SET_UP = "POST /api/portal/auth/totp/confirm";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
// the portal's words (security.ENDED_SENTENCES, routes_employee.NEEDS_APPROVAL) - neither names a country
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve "
  + "it. Your administrators have been told.";
const NEEDS = "This sign-in is from outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told - sign in again once they have approved it.";
const PAUSED = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const outside = (detail = OUTSIDE) => ({ status: 401, body: { detail, code: "outside_country" } });
const paused = { status: 401, body: { detail: PAUSED, code: "confirm_again" } };
const ok = { body: { status: "ok" } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW_BODY = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                pending_escalations: [] } };
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);             // no sign-out was sent for a refusal
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const heading = () => document.querySelector("#view h2");
const line = () => document.getElementById("outside");
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), [OVERVIEW]: OVERVIEW_BODY, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// The session's answers in turn: the page's own check at load and the watch's first poll (both fine), then
// the watch's next polls - a minute apart while the idle end is far.
const polls = (...answers) => [session()(), session()(), ...answers];

describe("a running sign-in on a network Block refuses", () => {
  test("is no end: the tab stays signed in and says the server's sentence in one alert line", async () => {
    await employee({ [EMP_SESSION]: polls(outside(), session()()) });
    expect(region("outside")).toBe("");
    await wait(MIN);
    expect(server.sent(EMP_SESSION)).toHaveLength(3);
    expect(heading().textContent).toBe("My training dashboard");
    expect(document.getElementById("who").textContent).toBe("ann@example.test");
    expect(line().getAttribute("role")).toBe("alert");
    expect(line().closest(".notices")).not.toBeNull();             // with the page's other messages
    expect(region("outside")).toBe(OUTSIDE);
    expect(region("oops")).toBe("");                               // one alert, not two
  });

  test("the line stays until a request of this account goes through - then it goes", async () => {
    await employee({ [EMP_SESSION]: polls(outside(), outside(), session()()) });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    await wait(MIN);                                               // refused again: still said
    expect(server.sent(EMP_SESSION)).toHaveLength(4);
    expect(region("outside")).toBe(OUTSIDE);
    await wait(MIN);                                               // from a trusted network: through
    expect(server.sent(EMP_SESSION)).toHaveLength(5);
    expect(region("outside")).toBe("");
    expect(heading().textContent).toBe("My training dashboard");
  });

  test("said once: a second refusal does not say it again", async () => {
    await employee({ [EMP_SESSION]: polls(outside(), outside(), outside()) });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    const changes = [];
    const watcher = new MutationObserver((records) => changes.push(...records));
    watcher.observe(line(), { childList: true, characterData: true, subtree: true });
    await wait(2 * MIN);
    expect(server.sent(EMP_SESSION)).toHaveLength(5);
    expect(changes.concat(watcher.takeRecords())).toEqual([]);
    watcher.disconnect();
    expect(region("outside")).toBe(OUTSIDE);
  });

  test("the server's own words are said - its sentence, or the page's when it gave none", async () => {
    await employee({ [EMP_SESSION]: polls(outside("Not from this network - the server's own words."),
                                          session()(), { status: 401, body: { code: "outside_country" } },
                                          session()(), outside("   ")) });
    await wait(MIN);
    expect(region("outside")).toBe("Not from this network - the server's own words.");
    await wait(MIN);
    expect(region("outside")).toBe("");
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);                       // no sentence: the page's own
    await wait(MIN);
    expect(region("outside")).toBe("");
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);                       // a blank one: the page's own
    expect(heading().textContent).toBe("My training dashboard");
  });

  test("a page's own request refused: it says why where it is, and the tab stays signed in", async () => {
    const pages = employeePages();
    const twice = (key) => [outside(), pages[key]];
    // every request from that network is refused - the watch's first poll too
    await employee({ [EMP_SESSION]: [session()(), outside(), session()()], [ME]: twice(ME),
                     [ASSIGNMENTS]: twice(ASSIGNMENTS), [POLICIES]: twice(POLICIES) });
    expect(heading().textContent).toBe("Your training could not be loaded");
    expect(document.querySelector("#view p").textContent).toBe(OUTSIDE);
    expect(region("outside")).toBe(OUTSIDE);
    expect(document.getElementById("logoutBtn").classList.contains("hidden")).toBe(false);
    button("Try again").click();                                   // from a trusted network
    await wait(200);
    expect(heading().textContent).toBe("My training dashboard");
    expect(region("outside")).toBe("");
  });

  test("a sign-out takes the line with it", async () => {
    await employee({ [EMP_SESSION]: polls(outside()), [LOGOUT]: { status: 204 } });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    document.getElementById("logoutBtn").click();
    await wait(200);
    expect(heading().textContent).not.toBe("My training dashboard");
    expect(region("outside")).toBe("");
  });

  test("an end takes the line with it - its own screen says why", async () => {
    await employee({ [EMP_SESSION]: polls(outside(), signedOut("signed_in_elsewhere", "You were signed out.")),
                     [LOGOUT]: { status: 204 } });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    await wait(MIN);
    expect(heading().textContent).toBe("You are signed out");
    expect(region("outside")).toBe("");
    expect(region("oops")).toBe("You were signed out.");
  });

  test("another account in this browser takes the line with it", async () => {
    await employee({ [EMP_SESSION]: polls(outside(), { status: 409, body: {
      detail: "This browser is now signed in to another account.", code: "other_account" } }) });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    await wait(MIN);
    expect(heading().textContent).toBe("Signed in to another account");
    expect(region("outside")).toBe("");
  });

  // A request of a sign-in this tab has left (another account took the browser, then the tab went on as
  // that one): its late answer is not this account's - it neither says the line nor takes it away.
  async function leftLate(bobRefused) {
    const pages = employeePages();
    const held = deferred();
    const bob = session({ id: "u2", email: "bob@example.test" });
    const bobsPages = { ...pages, [ME]: { body: { ...pages[ME].body, id: "u2", email: "bob@example.test" } } };
    const bobs = (key) => (bobRefused ? outside() : bobsPages[key]);   // bob's requests: all through, or all refused
    await employee({ [EMP_SESSION]: [session()(), session()(), { status: 409, body: {
                       detail: "This browser is now signed in to another account.", code: "other_account" } },
                                     bob(), bobRefused ? outside() : bob(), bob()],
                     [ME]: [() => held.promise, bobs(ME)], [ASSIGNMENTS]: [pages[ASSIGNMENTS], bobs(ASSIGNMENTS)],
                     [POLICIES]: [pages[POLICIES], bobs(POLICIES)] });
    await wait(MIN);                                               // ann's tab: another account now
    expect(heading().textContent).toBe("Signed in to another account");
    button("Continue as that account").click();
    await wait(200);
    expect(document.getElementById("who").textContent).toBe("bob@example.test");
    return held;
  }
  test("a refusal for a sign-in this tab has left says nothing", async () => {
    const held = await leftLate(false);
    held.resolve(outside());                                       // ann's request, refused late
    await wait(200);
    expect(region("outside")).toBe("");
  });
  test("a request of a sign-in this tab has left going through does not take the line away", async () => {
    const held = await leftLate(true);
    expect(region("outside")).toBe(OUTSIDE);                       // bob's network is refused
    held.resolve(employeePages()[ME]);                             // ann's request, through late
    await wait(200);
    expect(region("outside")).toBe(OUTSIDE);
  });

  test("the watch goes by its last answer: \"Still there?\" still comes before the idle end", async () => {
    const near = session({ idleMin: 4 });
    await employee({ [EMP_SESSION]: [near(), near(), outside()] });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    expect(dialog()?.open ?? false).toBe(false);
    await wait(MIN + 1000);
    expect(dialog().open).toBe(true);
    expect(heading().textContent).toBe("My training dashboard");
  });

  test("\"Still there?\": a Stay Block refused is said in the dialog, which stays - no end", async () => {
    await employee({ [EMP_SESSION]: session({ idleMin: 3 }), [KEEP]: outside() });
    await wait(MIN + 1000);
    expect(dialog().open).toBe(true);
    button("Stay signed in", dialog()).click();
    await wait(200);
    expect(document.getElementById("still-err").textContent).toBe(OUTSIDE);
    expect(dialog().open).toBe(true);
    expect(heading().textContent).toBe("My training dashboard");
  });

  test("a tab opened there: its sign-in could not be checked - never \"You are signed out\"", async () => {
    await employee({ [EMP_SESSION]: [outside(), session()()] });
    expect(heading().textContent).toBe("Your sign-in could not be checked");
    expect(document.querySelector("#view p").textContent).toBe(OUTSIDE);
    expect(region("oops")).toBe(OUTSIDE);
    expect(region("outside")).toBe("");                            // no account in this tab yet
    button("Try again").click();
    await wait(200);
    expect(heading().textContent).toBe("My training dashboard");
  });

  test("an administrator's sign-in: no end either", async () => {
    const as = session(ADMIN);
    await admin({ [ADM_SESSION]: [as(), as(), outside(), as()] });
    await wait(MIN);
    expect(region("outside")).toBe(OUTSIDE);
    expect(heading().textContent).not.toBe("You are signed out");
    expect(document.getElementById("who").textContent).toBe("boss@acme.test");
    await wait(MIN);
    expect(region("outside")).toBe("");
  });
});

describe("the code to go on, from a network Block refuses", () => {
  const asked = () => document.getElementById("confirm-dlg");
  const field = () => document.getElementById("cc");
  function sendCode(code) {
    field().value = code;
    field().focus();
    field().form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(200);
  }

  test("refused before any code is looked at: said in its dialog, the code kept, the requests waiting", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: [outside(), ok] });
    expect(asked().open).toBe(true);
    await sendCode("123456");
    expect(asked().open).toBe(true);                               // the question stays
    expect(document.getElementById("confirm-err").textContent).toBe(OUTSIDE);
    expect(field().value).toBe("123456");                          // not looked at: not used
    expect(field().getAttribute("aria-invalid")).toBeNull();       // nothing in it is wrong
    expect(document.activeElement).toBe(field());
    expect(server.sent(ME)).toHaveLength(1);                       // still waiting
    expect(heading().textContent).not.toBe("You are signed out");
    await sendCode("123456");                                      // from a trusted network
    expect(asked().open).toBe(false);
    expect(server.sent(ME)).toHaveLength(2);
    expect(heading().textContent).toBe("My training dashboard");
    expect(region("outside")).toBe("");
  });

  test("an administrator's code to go on too", async () => {
    await admin({ [OVERVIEW]: [paused, OVERVIEW_BODY],
                  "POST /api/portal/admin/auth/session/confirm": [outside(), ok] });
    expect(asked().open).toBe(true);
    await sendCode("654321");
    expect(asked().open).toBe(true);
    expect(document.getElementById("confirm-err").textContent).toBe(OUTSIDE);
    await sendCode("654321");
    expect(asked().open).toBe(false);
    expect(server.sent(OVERVIEW)).toHaveLength(2);
  });

  test("shown again while its question waits: Block's refusal of the read asked again is no end", async () => {
    const pages = employeePages();
    const held = deferred();
    await employee({ [ME]: [paused, () => held.promise, pages[ME]], [CONFIRM]: ok });
    expect(asked().open).toBe(true);
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
    held.resolve(outside());
    await wait(200);
    expect(asked().open).toBe(true);                               // the question stays
    expect(heading().textContent).not.toBe("You are signed out");
    expect(region("outside")).toBe(OUTSIDE);
    await sendCode("123456");
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("My training dashboard");
  });
});

describe("a sign-in Block stops (403 needs_approval)", () => {
  const EMAIL = "ann@example.test";
  const step = (next) => ({ next, email: EMAIL,
                            expires_at: new Date(T0 + 5 * MIN).toISOString().replace("Z", "+00:00") });
  const begins = (next) => () => {
    document.cookie = "portal_pending_csrf=proof-1; path=/";
    return { body: step(next) };
  };
  const stopped = { status: 403, body: { detail: NEEDS, code: "needs_approval" } };
  function submit(values) {
    for (const [id, value] of Object.entries(values)) document.getElementById(id).value = value;
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(200);
  }
  async function passwordStep(next, routes) {
    server = portalServer({ [EMP_SESSION]: signedOut(), [LOGIN]: begins(next), ...routes });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await submit({ le: EMAIL, lp: "correct horse battery staple" });
  }
  async function adminForm(answer) {
    server = portalServer({ [ADM_SESSION]: signedOut(), [ADM_LOGIN]: answer });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
  }

  test("at the code: back to the password - the address kept, the server's sentence said", async () => {
    await passwordStep("code", { [CODE]: stopped });
    await submit({ cs: "123456" });
    expect(heading().textContent).toBe("Sign in");
    expect(document.getElementById("le").value).toBe(EMAIL);
    expect(region("oops")).toBe(NEEDS);
    expect(document.activeElement).toBe(heading());
  });

  test("at the set-up's code too", async () => {
    const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
    await passwordStep("set_up", { [START]: { body: KEY }, [SET_UP]: stopped });
    await submit({ su: "123456" });
    expect(heading().textContent).toBe("Sign in");
    expect(region("oops")).toBe(NEEDS);
  });

  test("an administrator: the server's sentence; the password and the used code are emptied", async () => {
    await adminForm(stopped);
    await submit({ ae: ADMIN.email, ap: "correct horse battery staple", ac: "123456" });
    expect(server.sent(ADM_LOGIN)).toHaveLength(1);
    expect(region("oops")).toBe(NEEDS);
    expect(heading().textContent).toBe("Administrator sign in");     // the start of its sign-in
    expect(document.getElementById("ae").value).toBe(ADMIN.email);
    expect(document.getElementById("ap").value).toBe("");
    expect(document.getElementById("ac").value).toBe("");             // used: typed again it is refused
  });

  test("an administrator's other refusals keep what was typed (as before)", async () => {
    await adminForm({ status: 401, body: { detail: "incorrect email, password or code" } });
    await submit({ ae: ADMIN.email, ap: "x", ac: "000000" });
    expect(region("oops")).toBe("incorrect email, password or code");
    expect(document.getElementById("ap").value).toBe("x");
    expect(document.getElementById("ac").value).toBe("000000");
  });
});
