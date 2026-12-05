// FX131 (the final review's FQF-1; the manager's N641 - N629 holds for a sign-in in the MIDDLE too): a link page
// (#link=... - an activation, a confirmation, a reset) opened while a sign-in is still on its way takes the tab over
// from it. FX100 moved the pages' counters, the epoch and the watch - not the sign-in's own run: a code step's late
// yes signed in and drew that account's dashboard over "Choose a new password" (its watch started, the header naming
// it), a late refusal was said over the form or sent the tab back to the password, the password step had no guard at
// all (its late answer drew the code step there), and the administrator's sign-in (its email, password and code go
// in one request) drew its pages there too. Now the link page drops the sign-in's run: a late answer is one for a
// sign-in the page has left - a yes is signed out at once, quietly, as that account (C1's way), a refusal is not
// said, and nothing is ever drawn over the link's form; the administrator's sign-in is guarded the same way.
import { deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
const INSPECT = "POST /api/portal/account/link/inspect";
const COMPLETE = "POST /api/portal/account/link/complete";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const EMAIL = "ann@example.test";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const UNTIL = "2026-11-19T17:00:00+00:00";
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const START_AGAIN = "This sign-in has ended - sign in again with your password.";
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const LINK_FORM = "Choose a new password";
const PASSWORD = "a long passphrase here";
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
function submit(values) {
  for (const [id, value] of Object.entries(values)) $(id).value = value;
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
// the password step's answer sets the unfinished sign-in's cookies (its CSRF one readable) - as the server does
const begins = (next) => () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: { next, email: EMAIL, expires_at: "2026-11-19T09:05:00+00:00" } };
};
const signedIn = (more = {}) => ({ body: { user: { id: "u1", email: EMAIL }, signed_in_until: UNTIL,
                                           recovery_codes_left: null, ...more } });
// the sign-in form; nobody signed in yet (a watch started later would be answered as signed in - the old page's)
async function form(mode, routes) {
  const watched = mode === "admin" ? { [ADM_SESSION]: [signedOut(), session(ADMIN)], [OVERVIEW_READ]: OVERVIEW }
    : { [EMP_SESSION]: [signedOut(), session()], ...employeePages() };
  server = portalServer({ ...watched, [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } },
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter(mode);
  await wait(200);
}
// a link opened in this tab meanwhile (its token in the fragment): the link page takes the tab over
async function linkOpened() {
  window.location.hash = "#link=tok-123";
  await wait(200);
  expect(h1()).toBe(LINK_FORM);
}
// whatever came late: the link's form stands, the header names no one, nothing is said over it
function linkPageStands() {
  expect(h1()).toBe(LINK_FORM);
  expect($("np1")).not.toBeNull();
  expect($("who").textContent).toBe("");
  expect(region("say")).toBe("");
  expect(region("oops")).toBe("");
}
const polls = (key) => server.sent(key).length;

describe("an employee's sign-in on its way when a link page opens (FX131)", () => {
  test("a code's late yes: signed out at once, quietly, as that account - never drawn over the link's form",
    async () => {
      const held = deferred();
      await form("employee", { [LOGIN]: begins("code"), [CODE]: () => held.promise,
                               [EMP_OUT]: { body: { status: "signed_out" } } });
      await submit({ le: EMAIL, lp: PASSWORD });
      expect(h1()).toBe("Enter your code");
      await submit({ cs: "123456" });                                 // the code on its way
      await linkOpened();
      const watchedBefore = polls(EMP_SESSION);
      held.resolve(signedIn());
      await wait(400);
      linkPageStands();
      expect(server.sent(EMP_OUT)).toHaveLength(1);
      expect(server.sent(EMP_OUT)[0].headers["X-Portal-As"]).toBe("u1");   // that account - never a newer one
      expect(server.sent("GET /api/portal/me")).toEqual([]);               // no dashboard
      expect(polls(EMP_SESSION)).toBe(watchedBefore);                       // no watch for it
    });

  test("a set-up's late yes: signed out at once as that account - no recovery codes over the link's form",
    async () => {
      const held = deferred();
      await form("employee", { [LOGIN]: begins("set_up"), [START]: { body: KEY }, [CONFIRM]: () => held.promise,
                               [EMP_OUT]: { body: { status: "signed_out" } } });
      await submit({ le: EMAIL, lp: PASSWORD });
      expect(h1()).toBe("Set up two-step sign-in");
      await submit({ su: "123456" });
      await linkOpened();
      held.resolve(signedIn({ recovery_codes: ["AAAA-BBBB-CC", "DDDD-EEEE-FF"] }));
      await wait(400);
      linkPageStands();
      expect(server.sent(EMP_OUT)[0].headers["X-Portal-As"]).toBe("u1");
      expect(document.body.textContent).not.toContain("AAAA-BBBB-CC");
    });

  test("... and a set-up's late yes the portal does not sign out: no codes, no dashboard either", async () => {
    const held = deferred();
    await form("employee", { [LOGIN]: begins("set_up"), [START]: { body: KEY }, [CONFIRM]: () => held.promise,
                             [EMP_OUT]: BUSY });
    await submit({ le: EMAIL, lp: PASSWORD });
    await submit({ su: "123456" });
    await linkOpened();
    held.resolve(signedIn({ recovery_codes: ["AAAA-BBBB-CC", "DDDD-EEEE-FF"] }));
    await wait(400);
    linkPageStands();
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(server.sent("GET /api/portal/me")).toEqual([]);
    expect(document.body.textContent).not.toContain("AAAA-BBBB-CC");
  });

  // (since the fix round's item 7 a late refusal that leaves the sign-in alive - a wrong code - gives it up, quietly:
  // a reload would have taken it up again - link-page-step-on-its-way.test.js; one that ended it gives up nothing)
  test.each([
    ["a wrong code", { status: 401, body: { detail: WRONG, code: "wrong_code", tries_left: 4 } }, 1],
    ["a sign-in that ended", { status: 401, body: { detail: START_AGAIN, code: "start_again" } }, 0],
  ])("a code's late refusal (%s) is not said, and does not send the tab back to the password", async (_, answer,
    givenUp) => {
    const held = deferred();
    await form("employee", { [LOGIN]: begins("code"), [CODE]: () => held.promise,
                             "POST /api/portal/auth/login/cancel": { body: { status: "cancelled" } } });
    await submit({ le: EMAIL, lp: PASSWORD });
    await submit({ cs: "000000" });
    await linkOpened();
    held.resolve(answer);
    await wait(400);
    linkPageStands();
    expect(server.sent("POST /api/portal/auth/login/cancel")).toHaveLength(givenUp);
  });

  test("the password step's late yes does not draw the code step over the link's form", async () => {
    const held = deferred();
    // (review R1-F1: the unfinished sign-in it made is given up at the server - left-sign-in-given-up.test.js)
    await form("employee", { [LOGIN]: () => held.promise,
                             "POST /api/portal/auth/login/cancel": { body: { status: "cancelled" } } });
    await submit({ le: EMAIL, lp: PASSWORD });                         // the password on its way
    await linkOpened();
    held.resolve(begins("code")());
    await wait(400);
    linkPageStands();
    expect($("cs")).toBeNull();
    expect(server.sent("POST /api/portal/auth/login/cancel")).toHaveLength(1);
  });

  test("the password step's late refusal is not said over the link's form", async () => {
    const held = deferred();
    await form("employee", { [LOGIN]: () => held.promise });
    await submit({ le: EMAIL, lp: PASSWORD });
    await linkOpened();
    held.resolve({ status: 401, body: { detail: "Incorrect email or password." } });
    await wait(400);
    linkPageStands();
  });

  test("a late yes the portal does not sign out: nothing is drawn over the link's form either - its 'Save my "
    + "password' then signs out whoever is signed in here", async () => {
    const held = deferred();
    await form("employee", { [LOGIN]: begins("code"), [CODE]: () => held.promise,
                             [EMP_OUT]: [BUSY, { body: { status: "signed_out" } }],
                             [COMPLETE]: { body: { email: "bob@example.test" } } });
    await submit({ le: EMAIL, lp: PASSWORD });
    await submit({ cs: "123456" });
    await linkOpened();
    held.resolve(signedIn());
    await wait(400);
    linkPageStands();                                                 // the account stays in the browser (N629)
    expect(server.sent("GET /api/portal/me")).toEqual([]);
    await submit({ np1: "a new long passphrase", np2: "a new long passphrase" });
    const outs = server.sent(EMP_OUT);
    expect(outs).toHaveLength(2);
    expect(outs[1].headers["X-Portal-As"]).toBeUndefined();          // whoever is signed in here
    expect(region("say")).toBe("Your password is set - sign in with it.");
  });
});

describe("an administrator's sign-in on its way when a link page opens (FX131)", () => {
  const ADMIN_YES = { body: { admin: ADMIN, signed_in_until: UNTIL } };
  async function adminSignIn(routes) {
    await form("admin", routes);
    await submit({ ae: ADMIN.email, ap: PASSWORD, ac: "123456" });  // email, password and code: one request
  }

  test("its late yes: signed out at once, quietly, as that administrator - never drawn over the link's form",
    async () => {
      const held = deferred();
      await adminSignIn({ [ADM_LOGIN]: () => held.promise, [ADM_OUT]: { body: { status: "signed_out" } } });
      await linkOpened();
      const watchedBefore = polls(ADM_SESSION);
      held.resolve(ADMIN_YES);
      await wait(400);
      linkPageStands();
      expect(server.sent(ADM_OUT)).toHaveLength(1);
      expect(server.sent(ADM_OUT)[0].headers["X-Portal-As"]).toBe("pa-1");
      expect(server.sent(ADM_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
      expect(server.sent(OVERVIEW_READ)).toEqual([]);                   // no administrator pages
      expect(polls(ADM_SESSION)).toBe(watchedBefore);                   // no watch for it
    });

  test("... and when the portal does not sign it out, nothing is drawn over the link's form either", async () => {
    const held = deferred();
    await adminSignIn({ [ADM_LOGIN]: () => held.promise, [ADM_OUT]: BUSY });
    await linkOpened();
    held.resolve(ADMIN_YES);
    await wait(400);
    linkPageStands();
    expect(server.sent(OVERVIEW_READ)).toEqual([]);
  });

  test("its late refusal is not said over the link's form", async () => {
    const held = deferred();
    await adminSignIn({ [ADM_LOGIN]: () => held.promise });
    await linkOpened();
    held.resolve({ status: 401, body: { detail: "Incorrect email, password or code." } });
    await wait(400);
    linkPageStands();
  });
});
