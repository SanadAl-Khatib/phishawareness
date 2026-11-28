// The reviewer's R2-F2 - R2-F4 and R2-Q1 (N654, chat 50's third round). (a) The record of a session the tab left named
// an ACCOUNT: once the same person had signed in properly in another tab of this browser (the browser's cookies are
// then that new session's), the tab's next try - the ladder, the next press, the next load - signed THAT session out.
// Now the record means the SESSION left: a SHA-256 of its CSRF cookie's value as the late yes set it (in memory and in
// the marker - never the value), and before every try the browser's session of that kind is checked against it - not
// the one left any more (another sign-in, a sign-out): the record goes and nothing is sent. (b) The next press gave the
// record up although its try failed and the session check got no usable answer: the record stays then - the line, the
// marker, the tries. (c) The next load said the line before its try: it is said only when that try does not work.
// (d) After the ladder's last try the line could outlive the session: one last try just past its idle end (30 minutes
// after its last request - the portal's sessions.IDLE - a minute late).
import { createHash } from "node:crypto";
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
const sha = (value) => createHash("sha256").update(value, "utf8").digest("hex");
// the browser's cookies as the server's answers set and remove them - one jar for every tab of the browser
const setCookie = (name, value) => { document.cookie = `${name}=${value}; path=/`; };
const dropCookie = (name) => { document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`; };
// every text the alert line takes from now on
function heardLine() {
  const took = [], box = $("left-in");
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return () => took.filter(Boolean);
}
// the administrator's sign-in sent and held, "Back to the start page", then its late yes - which sets ITS session's
// cookies (the CSRF one: `csrf`) - and its quiet sign-out as `routes` answers it
async function adminLeft(routes, csrf = "csrf-L") {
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
  held.resolve((() => { setCookie("portal_admin_csrf", csrf); return { body: { admin: ADMIN, signed_in_until: UNTIL } };
  })());
  await wait(400);
  expect(h2()).toBe(START);
}
const outs = () => server.sent(ADM_OUT);
// the same administrator signs in properly in ANOTHER tab of this browser: its answer sets the session's cookies anew
const signedInInAnotherTab = () => setCookie("portal_admin_csrf", "csrf-N");

describe("(a) the record means the session left - never another session of that account", () => {
  test("the marker keeps a SHA-256 of that session's CSRF value - never the value itself", async () => {
    await adminLeft({ [ADM_OUT]: BUSY });
    expect(line()).toBe(LEFT_ADMIN);
    expect(JSON.parse(marker())).toEqual({ admin: { as: "pa-1", session: sha("csrf-L") } });
    expect(marker()).not.toContain("csrf-L");
  });

  test("SHA-256 as node:crypto has it, whatever the value's length", async () => {
    for (const n of [1, 55, 56, 63, 64, 65, 119, 120, 200]) {
      const value = "abcdefghij".repeat(20).slice(0, n);
      await adminLeft({ [ADM_OUT]: BUSY }, value);
      expect(JSON.parse(marker()).admin.session).toBe(sha(value));
      unloadPortal();
    }
  });

  test("a proper sign-in of the same administrator in another tab since: the ladder's try sends nothing - the record "
    + "goes", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    signedInInAnotherTab();
    await wait(10_000);
    expect(outs()).toHaveLength(1);                                   // only the quiet sign-out at the late yes
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    await wait(40 * MIN);
    expect(outs()).toHaveLength(1);
  });

  test("... the next \"I'm an administrator\": nothing sent - the browser's own session is shown", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT], [ADM_SESSION]: [signedOut(), session(ADMIN)] });
    signedInInAnotherTab();
    page.App.enter("admin");
    await wait(400);
    expect(outs()).toHaveLength(1);
    expect(h2()).toBe("Overview");
    expect(line()).toBe("");
  });

  test("... the next load of this tab: nothing sent", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    vi.clearAllTimers();                                              // a reload: the page before it is gone
    page = loadPortal({ sameTab: true, cookies: { portal_csrf: "csrf-emp", portal_admin_csrf: "csrf-N" } });
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(1);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    expect(h2()).toBe(START);
  });

  test("its cookie gone (signed out in another tab): nothing sent, the record goes", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    dropCookie("portal_admin_csrf");
    await wait(10_000);
    expect(outs()).toHaveLength(1);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("still that session (its cookie set again, with the same value): tried as before", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    setCookie("portal_admin_csrf", "csrf-L");
    await wait(10_000);
    expect(outs()).toHaveLength(2);
    expect(outs()[1].headers["X-CSRF-Token"]).toBe("csrf-L");
    expect(line()).toBe("");
  });

  test("another tab's proper sign-in while the quiet sign-out was on its way: the record is still the session left",
    async () => {
      const quiet = deferred();
      await adminLeft({ [ADM_OUT]: [() => quiet.promise, OUT] });
      signedInInAnotherTab();                                         // lands before the quiet sign-out's refusal
      quiet.resolve(BUSY);
      await wait(400);
      expect(line()).toBe(LEFT_ADMIN);
      expect(JSON.parse(marker()).admin.session).toBe(sha("csrf-L"));
      await wait(10_000);
      expect(outs()).toHaveLength(1);                                 // the proper session is not signed out
      expect(line()).toBe("");
    });

  test("a late yes that left no CSRF cookie (cookies refused): no session of it here - no line, no tries", async () => {
    const held = deferred();
    server = portalServer({ [ADM_SESSION]: [signedOut()], [ADM_LOGIN]: () => held.promise, [ADM_OUT]: BUSY });
    page = loadPortal({ cookies: { portal_csrf: "csrf-emp" } });
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    $("ae").value = ADMIN.email; $("ap").value = "correct horse battery staple"; $("ac").value = "123456";
    $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    button("Back to the start page").click();
    await wait(200);
    held.resolve({ body: { admin: ADMIN, signed_in_until: UNTIL } });
    await wait(400);
    expect(outs()).toHaveLength(1);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    await wait(10 * MIN);
    expect(outs()).toHaveLength(1);
  });

  test("a marker of the shape before (the account only): not taken, and removed", async () => {
    server = portalServer({});
    sessionStorage.setItem(KEY, JSON.stringify({ admin: "pa-1" }));
    page = loadPortal({ sameTab: true });
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(0);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("the employee's session left for a link page: a proper sign-in in another tab since - nothing sent", async () => {
    const held = deferred();
    server = portalServer({ [EMP_SESSION]: [signedOut()], ...employeePages(),
                            [LOGIN]: () => { setCookie("portal_pending_csrf", "proof-1");
                                             return { body: { next: "code", email: EMAIL,
                                                              expires_at: "2026-11-28T09:05:00+00:00" } }; },
                            [CODE]: () => held.promise, [EMP_OUT]: [BUSY, OUT],
                            [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } } });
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
    held.resolve((() => {
      dropCookie("portal_pending_csrf");
      setCookie("portal_csrf", "csrf-E");
      return { body: { user: { id: "u1", email: EMAIL }, signed_in_until: UNTIL, recovery_codes_left: null } };
    })());
    await wait(400);
    expect(JSON.parse(marker())).toEqual({ employee: { as: "u1", session: sha("csrf-E") } });
    setCookie("portal_csrf", "csrf-N");                               // the employee's proper sign-in in another tab
    await wait(10_000);
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(line()).toBe("");
  });
});

describe("(b) the next press keeps the record while nothing could be checked", () => {
  test("its try refused, the session check unanswered: the line, the marker and the tries stay", async () => {
    await adminLeft({ [ADM_OUT]: BUSY, [ADM_SESSION]: [signedOut(), BUSY] });
    page.App.enter("admin");
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(h2()).toBe("Your sign-in could not be checked");
    expect(line()).toBe(LEFT_ADMIN);
    expect(JSON.parse(marker())).toEqual({ admin: { as: "pa-1", session: sha("csrf-L") } });
    await wait(10_000);
    expect(outs()).toHaveLength(3);                                   // the ladder goes on
  });

  test("... then \"Try again\" tries first again - done: the sign-in form, the line goes", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, BUSY, OUT], [ADM_SESSION]: [signedOut(), BUSY, signedOut()] });
    page.App.enter("admin");
    await wait(400);
    button("Try again").click();
    await wait(400);
    expect(outs()).toHaveLength(3);
    expect(h2()).toBe("Administrator sign in");
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("its try refused, the session check says the session ended: the record goes", async () => {
    await adminLeft({ [ADM_OUT]: BUSY, [ADM_SESSION]: [signedOut(), signedOut("idle", "You were signed out.")] });
    page.App.enter("admin");
    await wait(400);
    expect(h2()).toBe("You are signed out");
    expect(line()).toBe("");
    expect(marker()).toBeNull();
    const sent = outs().length;                                       // (the signed-out screen's own ?ended=1 too)
    await wait(10 * MIN);
    expect(outs()).toHaveLength(sent);                                // no try any more
  });
});

describe("(c) the next load says the line only when its try does not work", () => {
  test("the try works: nothing is ever said", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, OUT] });
    vi.clearAllTimers();                                              // a reload: the page before it is gone
    page = loadPortal({ sameTab: true, cookies: { portal_csrf: "csrf-emp", portal_admin_csrf: "csrf-L" } });
    const said = heardLine();
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(said()).toEqual([]);
    expect(line()).toBe("");
  });

  test("both kinds at a load: each said only once ITS try did not work", async () => {
    const held = deferred();
    server = portalServer({ [ADM_OUT]: () => held.promise, [EMP_OUT]: BUSY });
    sessionStorage.setItem(KEY, JSON.stringify({ admin: { as: "pa-1", session: sha("csrf-L") },
                                                 employee: { as: "u1", session: sha("csrf-E") } }));
    page = loadPortal({ sameTab: true, cookies: { portal_csrf: "csrf-E", portal_admin_csrf: "csrf-L" } });
    const said = heardLine();
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(1);
    expect(server.sent(EMP_OUT)).toHaveLength(1);
    expect(line()).toBe(LEFT_EMPLOYEE);                               // the employee's try refused; the other on its way
    held.resolve(OUT);
    await wait(400);
    expect(line()).toBe(LEFT_EMPLOYEE);
    expect(said()).toEqual([LEFT_EMPLOYEE]);
  });

  test("the try refused: said once, then - and tried again later", async () => {
    await adminLeft({ [ADM_OUT]: BUSY });
    vi.clearAllTimers();
    page = loadPortal({ sameTab: true, cookies: { portal_csrf: "csrf-emp", portal_admin_csrf: "csrf-L" } });
    const said = heardLine();
    page.App.boot();
    await wait(400);
    expect(outs()).toHaveLength(2);
    expect(said()).toEqual([LEFT_ADMIN]);
    await wait(10_000);
    expect(outs()).toHaveLength(3);
    expect(said()).toEqual([LEFT_ADMIN]);
  });
});

describe("(d) one last try just past the session's idle end", () => {
  test("31 minutes after the third try; answered signed out: the line goes", async () => {
    await adminLeft({ [ADM_OUT]: [BUSY, BUSY, BUSY, BUSY, OUT] });
    await wait(10_000);
    await wait(MIN);
    await wait(5 * MIN);
    expect(outs()).toHaveLength(4);                                   // the quiet one and the three
    await wait(31 * MIN - 1_000);
    expect(outs()).toHaveLength(4);
    expect(line()).toBe(LEFT_ADMIN);
    await wait(1_000);
    expect(outs()).toHaveLength(5);
    expect(line()).toBe("");
    expect(marker()).toBeNull();
  });

  test("that one refused too: nothing more - the line stays", async () => {
    await adminLeft({ [ADM_OUT]: BUSY });
    await wait(10_000 + MIN + 5 * MIN + 31 * MIN);
    expect(outs()).toHaveLength(5);
    await wait(8 * 60 * MIN);
    expect(outs()).toHaveLength(5);
    expect(line()).toBe(LEFT_ADMIN);
  });
});
