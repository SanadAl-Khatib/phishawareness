// Phase 8, chat 56, item 3b (the manager's N1811 - D9's finding, checked in the code: N1955). The employee's dashboard
// data the page keeps - to draw a page chosen in the rail without reading again - was never told which sign-in of the
// browser it was read under. D9's case does not happen: a sign-out here empties the rail, and the next sign-in here
// draws it again only with its own data (pinned below). But a tab LEFT OPEN on an employee's pages keeps its rail
// while the browser's sign-in changes in ANOTHER tab - a sign-out there, or another person's sign-in there (one
// sign-in of a kind per browser): a page chosen in it was drawn from the data kept, with no request - so the server's
// refusal (401, 409), which is how the tab learns its account has left, never came, and that employee's training,
// status, risk and policies were shown to whoever sat at the browser, until the tab's watch asked (shown again: at
// once; else within a minute). Now the sign-in's own value (its CSRF cookie - one per sign-in, readable by the page)
// is noted when a read is SENT and compared when a page is chosen: another one, or none, and the page reads again -
// the server's answer brings the end, or "Signed in to another account". The same sign-in's pages are still drawn
// from the data kept.
import { buttonsIn, deferred, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const EMP_SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const LOGOUT = "POST /api/portal/auth/logout";
const OTHER = { status: 409, body: { detail: "This browser is now signed in to another account.",
                                     code: "other_account" } };
const OUT = { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } };
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
const ANN = { id: "u1", email: "ann@example.test", name: "Ann", csrf: "csrf-ann" };
const BOB = { id: "u2", email: "bob@example.test", name: "Bob", csrf: "csrf-bob" };
const ME_OF = (who) => ({ id: who.id, email: who.email, status: who === ANN ? "active" : "remediation",
                          outstanding_count: 1, unacked_policies: 1, needs_inperson: false,
                          risk: { band: who === ANN ? "Low" : "High", hrs: 10 } });
const LESSON_OF = (who) => [{ id: `a-${who.id}`, status: "assigned", reason: "manual",
                              module: { title: `${who.name}'s lesson`, kind: "video", level: 1, description: "" } }];
const POLICY_OF = (who) => [{ id: `p-${who.id}`, title: `${who.name}'s policy`, version: "1.0",
                              body_html: "<p>Text.</p>", file_name: null, acknowledged: false, acknowledged_at: null }];
let server, page, browser;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent;
const view = () => $("view").textContent;
const railPages = () => [...$("sideNav").querySelectorAll("button")].map((b) => b.querySelector(".label").textContent);
async function tap(label) {
  const b = buttonsIn($("view")).find((x) => x.textContent.trim().startsWith(label));
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// The browser's employee sign-in changes - in another tab, or by a server's answer here: its cookie with it (the
// session's CSRF value, set by the sign-in's answer and removed by the sign-out's - security.set_session_cookies)
function signedIn(who) {
  browser = who;
  document.cookie = who ? `portal_csrf=${who.csrf}; path=/` : "portal_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
}
// The server answers for the browser's sign-in now: none - 401; the tab names another account (X-Portal-As) - 409,
// before anything happens (security.check_tab); a request that names none is not refused
const as = (req, answer) => {
  if (!browser) return OUT;
  const named = req.headers["X-Portal-As"];
  return named !== undefined && named !== browser.id ? OTHER : answer(browser);
};
const policiesNow = (req) => as(req, (who) => ({ body: POLICY_OF(who) }));
function portal() {
  server = portalServer({
    [EMP_SESSION]: (req) => as(req, (who) => session({ id: who.id, email: who.email })()),
    [ME]: (req) => as(req, (who) => ({ body: ME_OF(who) })),
    [ASSIGNMENTS]: (req) => as(req, (who) => ({ body: LESSON_OF(who) })),
    [POLICIES]: policiesNow,
    [LOGOUT]: { status: 204 },
  });
  page = loadPortal({ cookies: { portal_csrf: ANN.csrf, portal_admin_csrf: "csrf-adm" } });
  page.App.boot();
}
// Ann signed in in this tab: her My training drawn
async function annSignedIn() {
  browser = ANN;
  portal();
  page.App.enter("employee");
  await wait(200);
  expect(h1()).toBe("My training");
  expect(view()).toContain("Ann's lesson");
}

describe("the dashboard's data kept is current only for the browser's sign-in it was read under", () => {
  test("another person signed in in another tab: Policies chosen in the tab left open reads again - nothing of "
    + "the data kept is drawn, and the tab says the browser is another account's now", async () => {
    await annSignedIn();
    const reads = server.sent(ME).length;
    signedIn(BOB);
    await tap("Policies");
    expect(view()).not.toContain("Ann's policy");                       // was: her policies, from the data kept
    expect(h1()).toBe("Signed in to another account");
    expect(server.sent(ME)).toHaveLength(reads + 1);                      // read again, as Ann: refused (409)
    expect(server.sent(ME).at(-1).headers["X-Portal-As"]).toBe("u1");
  });

  test("the employee signed out in another tab: My training chosen in the tab left open reads again - the "
    + "signed-out screen, nothing of the data kept", async () => {
    await annSignedIn();
    await tap("Policies");                                                // the same sign-in: from the data kept
    expect(view()).toContain("Ann's policy");
    signedIn(null);
    await tap("My training");
    expect(view()).not.toContain("Ann's lesson");                        // was: her training, from the data kept
    expect(h1()).toBe("You are signed out");
  });

  test.each([
    ["History", "GET /api/portal/history"],
    ["Two-step sign-in", "GET /api/portal/two-step"],
    ["Security", "GET /api/portal/security"],
  ])("another person signed in in another tab: %s chosen in the tab left open - its header is not drawn from the "
    + "data kept: the dashboard is read again first, and its refusal ends it there", async (label, own) => {
    const held = deferred();
    await annSignedIn();
    server.on(own, () => held.promise);                                   // its own read, held: what is drawn meanwhile
    signedIn(BOB);
    await tap(label);
    expect(h1()).toBe("Signed in to another account");                   // was: the page, its header Ann's
    expect($("view").querySelector(".badge.status")).toBe(null);
    expect(server.sent(own)).toHaveLength(0);
    held.resolve(OTHER);
    await wait(200);
  });

  test("a read SENT under one sign-in and answered after another person's in another tab: its data is not current "
    + "for that one - the next page chosen reads again", async () => {
    const held = deferred();
    browser = ANN;
    portal();
    server.on(POLICIES, [() => held.promise, policiesNow]);
    page.App.enter("employee");                                            // her first read: her policies on their way
    await wait(200);
    signedIn(BOB);                                                         // meanwhile, another tab
    held.resolve({ body: POLICY_OF(ANN) });                               // her read answers - sent as her
    await wait(200);
    expect(h1()).toBe("My training");                                     // her tab, her own read: drawn
    expect(view()).toContain("Ann's lesson");
    await tap("Policies");
    expect(view()).not.toContain("Ann's policy");                       // was: drawn from it, under Bob's sign-in
    expect(h1()).toBe("Signed in to another account");
  });

  test("(a pin) the same sign-in's pages are drawn from the data kept - nothing read again", async () => {
    await annSignedIn();
    await tap("Policies");
    await tap("My training");
    await tap("Policies");
    expect(view()).toContain("Ann's policy");
    expect(server.sent(POLICIES)).toHaveLength(1);
    expect(server.sent(ME)).toHaveLength(1);
  });

  test("(a pin - D9's case) a sign-out here, then the next sign-in here: while its first read is on its way, and "
    + "once it is refused, the rail holds no page - nothing of the data kept can be chosen; Try again reads",
    async () => {
      await annSignedIn();
      await tap("Policies");
      server.on(LOGOUT, () => { signedIn(null); return { status: 204 }; });   // the sign-out's answer clears it
      $("logoutBtn").click();
      await wait(200);
      expect(h1()).toBe("How would you like to continue?");
      expect(railPages()).toEqual([]);
      const held = deferred();
      server.on(POLICIES, [() => held.promise, policiesNow]);
      signedIn(BOB);                                                       // his sign-in (its cookie)
      $("choose-emp-t").closest("button").click();
      await wait(200);
      expect(railPages()).toEqual([]);                                    // his first read on its way: no page
      expect($("sideNav").hidden).toBe(true);
      held.resolve(BUSY);
      await wait(200);
      expect(h1()).toBe("Your training could not be loaded");
      expect(railPages()).toEqual([]);                                    // refused: still none
      expect(view()).not.toContain("Ann's");
      await tap("Try again");
      expect(h1()).toBe("My training");
      expect(view()).toContain("Bob's lesson");
      expect(railPages()).toContain("Policies");
      await tap("Policies");
      expect(view()).toContain("Bob's policy");
      expect(view()).not.toContain("Ann's policy");
    });
});
