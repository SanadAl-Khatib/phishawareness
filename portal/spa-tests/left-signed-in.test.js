// The reviewer's R1-Q1 - the manager's N654 (point 1 and 1b, both kinds): a late yes that made a SESSION for a
// sign-in the tab left (the administrator's at the start page or a link page; the employee's code step at a link page)
// is signed out at once, quietly, as that account - but when that sign-out was refused or unanswered, the browser kept
// a session nobody was told about, and the next "I'm an administrator" walked into it. Now an unwanted session is never
// used silently: (a) the sign-out is tried again - 10 s, then 1 minute, then 5 minutes later; (b) while it stands,
// nothing of it is drawn, and ONE alert line that stays says so; (c) the next "I'm an administrator" / "I'm an
// employee" tries the sign-out first - done: the sign-in form, as if nothing was left; not done: that session's pages,
// as for any signed-in session (the line has told); (d) so does the next load of the page in this tab (a marker in
// sessionStorage).
import { deferred, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const MIN = 60_000;
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const EMP_OUT = "POST /api/portal/auth/logout";
const OVERVIEW_READ = "GET /api/portal/admin/overview";
const INSPECT = "POST /api/portal/account/link/inspect";
const COMPLETE = "POST /api/portal/account/link/complete";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const EMAIL = "ann@example.test";
const UNTIL = "2026-11-28T17:00:00+00:00";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const OUT = { body: { status: "signed_out" } };
const START = "How would you like to continue?";
const LEFT_ADMIN = "A sign-in you left went through, and signing it out again did not work: this browser is signed "
  + "in to it. Choose \"I'm an administrator\" and sign out there.";
const LEFT_EMPLOYEE = "A sign-in you left went through, and signing it out again did not work: this browser is "
  + "signed in to it. Choose \"I'm an employee\" and sign out there.";
const KEY = "portal_left_signed_in";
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
const h2 = () => $("view").querySelector("h2").textContent;
const button = (label) => [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === label);
const line = () => $("left-in").textContent;
const marker = () => sessionStorage.getItem(KEY);
// every text the alert line takes from now on
function heardLine() {
  const took = [], box = $("left-in");
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return () => took.filter(Boolean);
}
// the administrator's sign-in sent and held, "Back to the start page", then its late yes
async function adminLeft(routes) {
  const held = deferred();
  server = portalServer({ [ADM_SESSION]: [signedOut()], [ADM_LOGIN]: () => held.promise, [OVERVIEW_READ]: OVERVIEW,
                          ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  $("ae").value = ADMIN.email; $("ap").value = "correct horse battery staple"; $("ac").value = "123456";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
  button("Back to the start page").click();
  await wait(200);
  const said = heardLine();
  held.resolve({ body: { admin: ADMIN, signed_in_until: UNTIL } });
  await wait(400);
  expect(h2()).toBe(START);                                           // nothing of it drawn (point 1)
  expect($("who").textContent).toBe("");
  return said;
}
const outs = () => server.sent(ADM_OUT);

describe("the administrator's sign-in left at the start page, its quiet sign-out refused", () => {
  test("the line says so, once, and stays; the sign-out is tried again 10 s, 1 minute and 5 minutes later",
    async () => {
      const said = await adminLeft({ [ADM_OUT]: BUSY });
      expect(outs()).toHaveLength(1);
      expect(line()).toBe(LEFT_ADMIN);
      expect(said()).toEqual([LEFT_ADMIN]);
      expect(JSON.parse(marker())).toEqual({ admin: { as: "pa-1", session: expect.stringMatching(/^[0-9a-f]{64}$/) } });
      await wait(9_000);
      expect(outs()).toHaveLength(1);                                 // not before 10 s
      await wait(1_000);
      expect(outs()).toHaveLength(2);
      await wait(MIN - 1_000);
      expect(outs()).toHaveLength(2);                                 // not before 1 minute after that
      await wait(1_000);
      expect(outs()).toHaveLength(3);
      await wait(5 * MIN - 1_000);
      expect(outs()).toHaveLength(3);                                 // not before 5 minutes after that
      await wait(1_000);
      expect(outs()).toHaveLength(4);
      for (const r of outs()) expect(r.headers["X-Portal-As"]).toBe("pa-1");
      await wait(20 * MIN);
      expect(outs()).toHaveLength(4);                                 // none in the 20 minutes after the third
      expect(line()).toBe(LEFT_ADMIN);
      expect(said()).toEqual([LEFT_ADMIN]);                           // said once
      expect(h2()).toBe(START);
    });

  test("a later try that works: the line goes, the marker too, no more tries", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    await wait(10_000);
    expect(outs()).toHaveLength(2);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    await wait(10 * MIN);
    expect(outs()).toHaveLength(2);
  });

  test("a later try answered 409 (another account signed in here since): nothing left - the line goes", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, { status: 409, body: { detail: "Another account.", code: "other_account" } }] });
    await wait(10_000);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    await wait(10 * MIN);
    expect(outs()).toHaveLength(2);
  });

  test("the next \"I'm an administrator\" tries the sign-out first - done: the sign-in form", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT], [ADM_SESSION]: [signedOut(), signedOut()] });
    const asked = server.requests.length;
    page.App.enter("admin");
    await wait(400);
    const keys = server.requests.slice(asked).map((r) => r.key);
    expect(keys).toEqual([ADM_OUT, ADM_SESSION]);                     // the sign-out first, then the session check
    expect(h2()).toBe("Administrator sign in");
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("... not done: that session's pages, as for any signed-in session - the line goes", async () => {
    await adminLeft({ [ADM_OUT]: BUSY, [ADM_SESSION]: [signedOut(), session(ADMIN)] });
    page.App.enter("admin");
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(h2()).toBe("Overview");
    expect($("who").textContent).toContain(ADMIN.email);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("... not done, and the session check finds no session (it ended meanwhile): the sign-in form, the line goes",
    async () => {
      await adminLeft({ [ADM_OUT]: BUSY, [ADM_SESSION]: [signedOut(), signedOut()] });
      page.App.enter("admin");
      await wait(400);
      expect(outs()).toHaveLength(2);
      expect(h2()).toBe("Administrator sign in");
      expect(line()).toBe("");
      expect(marker()).toBeNull();
      await wait(10 * MIN);
      expect(outs()).toHaveLength(2);                                 // nothing left to try again
    });

  test("a reload of the page in this tab tries the sign-out first - done: nothing said", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    vi.clearAllTimers();                                              // a reload: the page before it is gone
    page = loadPortal({ sameTab: true });
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(outs()[1].headers["X-Portal-As"]).toBe("pa-1");
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    expect(h2()).toBe(START);
  });

  test("... not done: the line says so at once, and the sign-out is tried again later", async () => {
    await adminLeft({ [ADM_OUT]: BUSY });
    vi.clearAllTimers();                                              // a reload: the page before it is gone
    page = loadPortal({ sameTab: true });
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(line()).toBe(LEFT_ADMIN);
    await wait(10_000);
    expect(outs()).toHaveLength(3);
  });

  test("another tab (a new load without the tab's storage) knows nothing of it", async () => {
    await adminLeft({ [ADM_OUT]: BUSY });
    page = loadPortal();
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(1);
    expect(line()).toBe("");
  });
});

describe("the employee's code step left for a link page, its quiet sign-out refused", () => {
  // the password step's yes (the code step drawn), the code sent and held, a link opened, then the code's late yes
  async function employeeLeft(routes) {
    const held = deferred();
    server = portalServer({ [EMP_SESSION]: [signedOut(), session()], ...employeePages(),
                            [LOGIN]: () => { document.cookie = "portal_pending_csrf=proof-1; path=/";
                                             return { body: { next: "code", email: EMAIL,
                                                              expires_at: "2026-11-28T09:05:00+00:00" } }; },
                            [CODE]: () => held.promise,
                            [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } }, ...routes });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    $("le").value = EMAIL; $("lp").value = "correct horse battery staple";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    $("cs").value = "123456";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    window.location.hash = "#link=tok-123";
    await wait(200);
    expect(h2()).toBe("Choose a new password");
    // the code's late yes: signed in - the server clears the unfinished sign-in's cookies, as the real one does
    document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    held.resolve({ body: { user: { id: "u1", email: EMAIL }, signed_in_until: UNTIL, recovery_codes_left: null } });
    await wait(400);
    expect(h2()).toBe("Choose a new password");                      // never drawn over the link's form (FX131)
  }
  test("the line says so, with the employee's way out; tried again later", async () => {
    await employeeLeft({ [EMP_OUT]: BUSY });
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(server.sent(EMP_OUT)[0].headers["X-Portal-As"]).toBe("u1");
    expect(line()).toBe(LEFT_EMPLOYEE);
    expect(JSON.parse(marker())).toEqual({ employee: { as: "u1", session: expect.stringMatching(/^[0-9a-f]{64}$/) } });
    await wait(10_000);
    expect(server.sent(EMP_OUT)).toHaveLength(2);
  });

  test("\"Save my password\" signs out whoever is signed in here: the line goes", async () => {
    await employeeLeft({ [EMP_OUT]: [BUSY, OUT], [COMPLETE]: { body: { email: "bob@example.test" } } });
    $("np1").value = "a long passphrase here"; $("np2").value = "a long passphrase here";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(server.sent(EMP_OUT)).toHaveLength(2);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("a new sign-in of that kind in this tab: the browser's session is the new one - the line goes", async () => {
    await employeeLeft({ [EMP_OUT]: BUSY, [COMPLETE]: { body: { email: "bob@example.test" } } });
    $("np1").value = "a long passphrase here"; $("np2").value = "a long passphrase here";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(line()).toBe(LEFT_EMPLOYEE);                               // the link's own sign-out refused too
    expect(h2()).toBe("Sign in");
    $("le").value = EMAIL; $("lp").value = "correct horse battery staple";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    $("cs").value = "234567";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(h2()).toBe("My training dashboard");
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("the next \"I'm an employee\" tries the sign-out first - done: the sign-in form", async () => {
    await employeeLeft({ [EMP_OUT]: [BUSY, OUT], [EMP_SESSION]: [signedOut(), signedOut()] });
    page.App.landing();
    page.App.enter("employee");
    await wait(400);
    expect(server.sent(EMP_OUT)).toHaveLength(2);
    expect(h2()).toBe("Sign in");
    expect(line()).toBe("");
  });
});

describe("as before", () => {
  test("the quiet sign-out answered at once: no line, no marker, no second try", async () => {
    await adminLeft({ [ADM_OUT]: OUT });
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    await wait(10 * MIN);
    expect(outs()).toHaveLength(1);
  });
});
