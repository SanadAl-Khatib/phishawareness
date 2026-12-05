// F1 point 1 (Phase 7b's Gate 2; the manager's N651 - FX131's rule, N641): "Back to the start page" pressed while a
// sign-in step was still on its way left that sign-in running in the page: the administrator's late yes bound the
// account (its watch with it) and drew its Overview over the start page, a late refusal was said there; the
// employee's password step's late yes drew the code step over the start page, its late refusal was said there. Now
// the start page drops the sign-in's run - the employee's (Emp.drop), and the administrator's counter (Adm.forget) -
// so a late answer is one for a sign-in the page has left: the administrator's yes is signed out at once, quietly,
// as that administrator (Adm.unwanted - FX131's N842); the employee's password step signs nobody in, and its yes is
// not taken (FX131's guard); a refusal is not said. Nothing is drawn over the start page.
import { deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait, buttonsIn
} from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMAIL = "ann@example.test";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const UNTIL = "2026-11-27T17:00:00+00:00";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const START = "How would you like to continue?";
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
const h1 = () => $("view").querySelector("h1").textContent;
const button = (label) => buttonsIn($("view")).find((b) => b.textContent.trim() === label);
// the form's fields filled and sent - its answer may be held: not waited for
function send(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
}
async function back() {
  const b = button("Back to the start page");
  b.focus();
  b.click();
  await wait(200);
  expect(h1()).toBe(START);
  expect(document.activeElement).toBe($("view").querySelector("h1"));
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
// the sign-in form; nobody signed in yet (a watch started later would be answered as signed in)
async function form(mode, routes) {
  const watched = mode === "admin" ? { [ADM_SESSION]: [signedOut(), session(ADMIN)], [OVERVIEW_READ]: OVERVIEW }
    : { [EMP_SESSION]: [signedOut(), session()], ...employeePages() };
  server = portalServer({ ...watched, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter(mode);
  await wait(200);
}
// The start page stays as it was once the late answer is in: its heading, the focus on it, the header names no one,
// and nothing said, alerted or toasted.
async function stays(held, answer) {
  const focus = document.activeElement, said = heard();
  held.resolve(typeof answer === "function" ? answer() : answer);
  await wait(400);
  expect(h1()).toBe(START);
  expect(document.activeElement).toBe(focus);
  expect($("who").textContent).toBe("");
  expect(said()).toEqual([]);
}

describe("the administrator's sign-in on its way, then \"Back to the start page\"", () => {
  const admin = { ae: ADMIN.email, ap: "correct horse battery staple", ac: "123456" };

  test("its late yes is signed out at once, quietly, as that administrator - nothing drawn, no watch", async () => {
    const held = deferred();
    await form("admin", { [ADM_LOGIN]: () => held.promise, [ADM_OUT]: { body: { status: "signed_out" } } });
    send(admin);
    await wait(200);
    await back();
    await stays(held, { body: { admin: ADMIN, signed_in_until: UNTIL } });
    expect(server.sent(ADM_OUT)).toHaveLength(1);
    expect(server.sent(ADM_OUT)[0].headers["X-Portal-As"]).toBe("pa-1");
    expect(server.sent(ADM_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(server.sent(OVERVIEW_READ)).toHaveLength(0);
    await wait(10 * 60_000);
    expect(server.sent(ADM_SESSION)).toHaveLength(1);                 // no watch polls
  });

  test("its late yes when the quiet sign-out is refused: nothing drawn either", async () => {
    const held = deferred();
    await form("admin", { [ADM_LOGIN]: () => held.promise, [ADM_OUT]: BUSY });
    send(admin);
    await wait(200);
    await back();
    await stays(held, { body: { admin: ADMIN, signed_in_until: UNTIL } });
    expect(server.sent(ADM_OUT)).toHaveLength(1);
    expect(server.sent(OVERVIEW_READ)).toHaveLength(0);
  });

  test("its late refusal is not said", async () => {
    const held = deferred();
    await form("admin", { [ADM_LOGIN]: () => held.promise });
    send(admin);
    await wait(200);
    await back();
    await stays(held, { status: 401, body: { detail: "Incorrect email, password or code." } });
  });

  test("the next sign-in from the start page works as before", async () => {
    const held = deferred();
    await form("admin", { [ADM_SESSION]: [signedOut(), signedOut(), session(ADMIN)],
                          [ADM_LOGIN]: [() => held.promise, { body: { admin: ADMIN, signed_in_until: UNTIL } }],
                          [ADM_OUT]: { body: { status: "signed_out" } } });
    send(admin);
    await wait(200);
    await back();
    await stays(held, { body: { admin: ADMIN, signed_in_until: UNTIL } });
    page.App.enter("admin");
    await wait(200);
    expect(h1()).toBe("Administrator sign in");
    send(admin);
    await wait(400);
    expect(server.sent(ADM_LOGIN)).toHaveLength(2);
    expect(h1()).toBe("Overview");
    expect($("who").textContent).toContain(ADMIN.email);
  });
});

describe("the employee's password step on its way, then \"Back to the start page\"", () => {
  const employee = { le: EMAIL, lp: "correct horse battery staple" };
  // the password step's yes sets the unfinished sign-in's cookies (its CSRF one readable) - as the server does
  const begins = () => {
    document.cookie = "portal_pending_csrf=proof-1; path=/";
    return { body: { next: "code", email: EMAIL, expires_at: "2026-11-27T09:05:00+00:00" } };
  };

  test("its late yes is not taken: no code step over the start page, nothing asked", async () => {
    const held = deferred();
    // (review R1-F1: the unfinished sign-in it made is given up at the server - left-sign-in-given-up.test.js)
    await form("employee", { [LOGIN]: () => held.promise,
                             "POST /api/portal/auth/login/cancel": { body: { status: "cancelled" } } });
    send(employee);
    await wait(200);
    await back();
    await stays(held, begins);
    expect(server.sent(LOGIN)).toHaveLength(1);
    expect(server.sent(STATE)).toHaveLength(0);
    expect(server.sent("POST /api/portal/auth/login/cancel")).toHaveLength(1);
  });

  test("its late refusal is not said", async () => {
    const held = deferred();
    await form("employee", { [LOGIN]: () => held.promise });
    send(employee);
    await wait(200);
    await back();
    await stays(held, { status: 401, body: { detail: "Incorrect email or password." } });
  });

  // (it pinned "the address typed stays for the next sign-in (as before)"; since N1822 the start page empties it: the
  // next "I'm an employee" may be the next person at this computer - typed-address-own-steps.test.js)
  test("the address typed does not stay for the next sign-in once the start page was gone back to (N1822)",
    async () => {
      const held = deferred();
      await form("employee", { [EMP_SESSION]: [signedOut(), signedOut(), session()], [LOGIN]: () => held.promise });
      send(employee);
      await wait(200);
      await back();
      await stays(held, { status: 401, body: { detail: "Incorrect email or password." } });
      page.App.enter("employee");
      await wait(200);
      expect(h1()).toBe("Sign in");
      expect($("le").value).toBe("");
    });
});

describe("\"Back to the start page\" with nothing on its way (as before)", () => {
  test.each([["employee", "Sign in"], ["admin", "Administrator sign in"]])("the %s's form: the start page, its heading focused",
    async (mode, title) => {
      await form(mode, {});
      expect(h1()).toBe(title);
      await back();
    });
});
