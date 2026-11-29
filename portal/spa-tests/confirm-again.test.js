// The code to go on (Phase 7a, N19 - the console's N97/N98 for the portal): a
// sign-in used from a network it has not used is paused by the portal (401
// `confirm_again` - NOT an end). Every request paused meanwhile waits on ONE
// question: the code dialog; a right code sends each of them again; a wrong
// one is said at the field; the 5th from that network ends the sign-in. For
// employees the portal checks the code; for administrators PhishAwareness does.
import {
  deferred, employeePages, loadPortal, portalServer, pressEscape, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const CONFIRM = "POST /api/portal/auth/session/confirm";
const ADM_CONFIRM = "POST /api/portal/admin/auth/session/confirm";
const ME = "GET /api/portal/me";
const OVERVIEW = "GET /api/portal/admin/overview";
const SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const FAILED = "You were signed out because wrong codes were typed for this sign-in from a network it had not "
  + "used. If that wasn't you, sign in again and look at the portal's Security page.";
const HINT = "After 5 wrong codes from this network, this sign-in ends. No phone at hand? Sign out, then sign in "
  + "again with a recovery code.";
const paused = { status: 401, body: { detail: SENTENCE, code: "confirm_again" } };
const OVERVIEW_BODY = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                                pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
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

const asked = () => document.getElementById("confirm-dlg");
const field = () => document.getElementById("cc");
const heading = () => document.querySelector("#view h1");
function sendCode(code) {
  field().value = code;
  field().focus();
  field().form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
// An employee signing in to the dashboard - `routes` decide what is paused.
async function employee(routes = {}) {
  const pages = employeePages();
  server = portalServer({ [EMP_SESSION]: session(), ...pages, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return pages;
}
async function admin(routes = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), [OVERVIEW]: OVERVIEW_BODY, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}

describe("an employee's sign-in on a new network", () => {
  test("a paused request waits for the code, then goes again", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: { body: { status: "ok" } } });
    expect(asked().open).toBe(true);
    expect(document.getElementById("confirm-h").textContent).toBe("Type your code to go on");
    expect(document.getElementById("confirm-p").textContent).toBe(SENTENCE);
    expect(document.getElementById("cc-hint").textContent).toBe(HINT);
    expect(asked().getAttribute("aria-labelledby")).toBe("confirm-h");
    expect(asked().getAttribute("aria-describedby")).toBe("confirm-p");
    expect(document.activeElement).toBe(field());
    expect(heading().textContent).not.toBe("My training");        // the dashboard waits
    await sendCode(" 123456 ");
    expect(server.sent(CONFIRM)).toHaveLength(1);
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "123456" });
    expect(server.sent(CONFIRM)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(asked().open).toBe(false);
    expect(server.sent(ME)).toHaveLength(2);
    expect(heading().textContent).toBe("My training");
  });

  test("requests paused together share one question - one code sends them all again", async () => {
    const pages = employeePages();
    const twice = (key) => [paused, pages[key]];
    await employee({ [ME]: twice(ME), "GET /api/portal/assignments": twice("GET /api/portal/assignments"),
                     "GET /api/portal/policies": twice("GET /api/portal/policies"),
                     [CONFIRM]: { body: { status: "ok" } } });
    expect(document.querySelectorAll("dialog[open]")).toHaveLength(1);
    await sendCode("123456");
    expect(server.sent(CONFIRM)).toHaveLength(1);
    for (const key of [ME, "GET /api/portal/assignments", "GET /api/portal/policies"]) {
      expect(server.sent(key)).toHaveLength(2);
    }
    expect(heading().textContent).toBe("My training");
  });

  test("the session watch is paused too - it never reads as signed out", async () => {
    const pages = employeePages();
    await employee({ [EMP_SESSION]: [session()(), paused, session()()], [ME]: pages[ME],
                     [CONFIRM]: { body: { status: "ok" } } });
    expect(asked().open).toBe(true);
    expect(heading().textContent).not.toBe("You are signed out");
    await sendCode("123456");
    expect(asked().open).toBe(false);
    expect(server.sent(EMP_SESSION)).toHaveLength(3);
    expect(heading().textContent).toBe("My training");
  });

  test("a wrong code is said at the field, which is emptied - the requests go on waiting", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]],
                     [CONFIRM]: { status: 403, body: { detail: WRONG, code: "wrong_code" } } });
    await sendCode("111111");
    expect(asked().open).toBe(true);
    expect(document.getElementById("cc-error").textContent).toBe(WRONG);
    expect(field().getAttribute("aria-invalid")).toBe("true");
    expect(field().value).toBe("");
    expect(document.activeElement).toBe(field());
    expect(server.sent(ME)).toHaveLength(1);
  });

  test("a lock says until when", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: { status: 429, body: {
      detail: LOCKED, code: "locked", until: "2026-10-28T09:15:00+00:00" } } });
    await sendCode("111111");
    expect(region("confirm-err")).toBe(`${LOCKED} Try again after 09:15.`);
    expect(asked().open).toBe(true);
  });

  test("the 5th wrong code ends the sign-in - the signed-out screen says why", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: { status: 401, body: {
      detail: FAILED, code: "network_code_failed" } }, "POST /api/portal/auth/logout": { status: 204 } });
    await sendCode("111111");
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("You are signed out");
    expect(document.querySelector("#view p").textContent).toBe(FAILED);
    expect(region("toast")).toBe("");                 // the waiting request says nothing more
    expect(server.sent(ME)).toHaveLength(1);
  });

  test("Escape does nothing - every request waits for the code", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]] });
    pressEscape();
    expect(asked().open).toBe(true);
  });

  test("Sign out is the other way out - the paused requests end with it", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    [...asked().querySelectorAll("button")].find((b) => b.textContent === "Sign out").click();
    await wait(200);
    expect(server.sent("POST /api/portal/auth/logout")).toHaveLength(1);
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("How would you like to continue?");
    expect(server.sent(ME)).toHaveLength(1);
    expect(region("toast")).toBe("");
  });

  test("the server's sentence is shown as text - never as markup", async () => {
    const pages = employeePages();
    const evil = "<img src=x onerror=alert(1)>";
    await employee({ [ME]: [{ status: 401, body: { detail: evil, code: "confirm_again" } }, pages[ME]] });
    expect(asked().querySelector("img")).toBeNull();
    expect(document.getElementById("confirm-p").textContent).toBe(evil);
  });

  test("a pause heard after the sign-out asks nothing", async () => {
    const held = deferred();
    await employee({ [ME]: () => held.promise.then(() => paused),
                     "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    page.App.logout();
    await wait(200);
    expect(heading().textContent).toBe("How would you like to continue?");
    held.resolve();
    await wait(200);
    expect(asked()).toBeNull();
    expect(heading().textContent).toBe("How would you like to continue?");
    expect(region("toast")).toBe("");
  });

  test("signed out while the page's first question waits: the start page stays", async () => {    server = portalServer({ [EMP_SESSION]: paused, "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    expect(asked().open).toBe(true);
    [...asked().querySelectorAll("button")].find((b) => b.textContent === "Sign out").click();
    await wait(200);
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("How would you like to continue?");
  });

  test("a later pause is a new question", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME], paused, pages[ME]], [CONFIRM]: { body: { status: "ok" } } });
    await sendCode("123456");
    expect(heading().textContent).toBe("My training");
    page.Emp.dashboard();
    await wait(200);
    expect(asked().open).toBe(true);
    expect(field().value).toBe("");
    await sendCode("654321");
    expect(server.sent(CONFIRM)).toHaveLength(2);
    expect(server.sent(ME)).toHaveLength(4);
  });
});

describe("an administrator's session on a new network", () => {
  test("the code goes to the admin confirm - PhishAwareness checks it", async () => {
    await admin({ [OVERVIEW]: [paused, OVERVIEW_BODY], [ADM_CONFIRM]: { body: { status: "ok" } } });
    expect(asked().open).toBe(true);
    expect(document.getElementById("cc-hint").textContent).toBe(`PhishAwareness checks it. ${HINT}`);
    await sendCode("123456");
    expect(server.sent(ADM_CONFIRM)).toHaveLength(1);
    expect(server.sent(ADM_CONFIRM)[0].json()).toEqual({ code: "123456" });
    expect(server.sent(ADM_CONFIRM)[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
    expect(server.sent(CONFIRM)).toHaveLength(0);
    expect(asked().open).toBe(false);
    expect(server.sent(OVERVIEW)).toHaveLength(2);
    expect(heading().textContent).toBe("Overview");
  });

  test("an answer that did not come empties the field - the code typed may have been used", async () => {
    await admin({ [OVERVIEW]: [paused, OVERVIEW_BODY], [ADM_CONFIRM]: { status: 503, body: {
      detail: "PhishAwareness cannot check your code right now - try again in a moment." } } });
    await sendCode("123456");
    expect(field().value).toBe("");
    expect(region("confirm-err")).toBe("PhishAwareness cannot check your code right now - try again in a moment.");
    expect(asked().open).toBe(true);
    expect(server.sent(OVERVIEW)).toHaveLength(1);
  });
});

// The pause's loose ends (Phase 7a, FX13 - the reviews' SECURITY / REACT Q-C):
// tests for the rules the build had called "equivalent" - each one holds here.
describe("the pause's loose ends (FX13)", () => {
  const LOGOUT = "POST /api/portal/auth/logout";
  test("an employee's question ends at the sign-out: the administrator's pages then ask for their own code",
    async () => {
      const pages = employeePages();
      await employee({ [ME]: [paused, pages[ME]], [LOGOUT]: { body: { status: "signed_out" } },
                       [ADM_SESSION]: [paused, session(ADMIN)()], [OVERVIEW]: OVERVIEW_BODY,
                       [ADM_CONFIRM]: { body: { status: "ok" } } });
      expect(asked().open).toBe(true);
      [...asked().querySelectorAll("button")].find((b) => b.textContent === "Sign out").click();
      await wait(200);
      expect(heading().textContent).toBe("How would you like to continue?");
      page.App.enter("admin");
      await wait(200);
      expect(asked().open).toBe(true);
      expect(document.getElementById("cc-hint").textContent).toBe(`PhishAwareness checks it. ${HINT}`);
      await sendCode("123456");
      expect(server.sent(ADM_CONFIRM)).toHaveLength(1);
      expect(server.sent(CONFIRM)).toHaveLength(0);
      expect(heading().textContent).toBe("Overview");
    });

  test("... and at an ended session", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [LOGOUT]: { status: 204 },
                     [ADM_SESSION]: [paused, session(ADMIN)()], [OVERVIEW]: OVERVIEW_BODY,
                     [ADM_CONFIRM]: { body: { status: "ok" } } });
    expect(asked().open).toBe(true);
    page.App.ended("employee", { code: "idle", detail: "You were signed out." });
    await wait(200);
    page.App.enter("admin");
    await wait(200);
    expect(asked().open).toBe(true);
    await sendCode("123456");
    expect(server.sent(ADM_CONFIRM)).toHaveLength(1);
    expect(heading().textContent).toBe("Overview");
  });

  test("a new sign-in ends the last one's question - its dialog does not stay over the new pages", async () => {
    server = portalServer({ [ADM_SESSION]: paused, [EMP_SESSION]: session(), ...employeePages() });
    page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    expect(asked().open).toBe(true);
    page.App.enter("employee");
    await wait(200);
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("My training");
    expect(server.sent(ADM_SESSION)).toHaveLength(1);          // the admin's question asked nothing more
  });

  test("the code's own request is never paused: a confirm answered confirm_again signs out", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: paused, [LOGOUT]: { status: 204 } });
    await sendCode("123456");
    expect(server.sent(CONFIRM)).toHaveLength(1);
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("You are signed out");
    expect(server.sent(ME)).toHaveLength(1);
  });

  test("the code goes once, however often it is sent", async () => {
    const held = deferred();
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: () => held.promise });
    field().value = "123456";
    page.App.confirmCode();
    page.App.confirmCode();
    await wait(200);
    expect(server.sent(CONFIRM)).toHaveLength(1);
    held.resolve({ body: { status: "ok" } });
    await wait(200);
    expect(heading().textContent).toBe("My training");
  });
});

// A close request the page cannot hold (Phase 7a, FX20): Chrome and Edge hold
// a dialog's `cancel` only once per click or key typed, so a second Escape in a
// row closed the code dialog anyway - and every request then waited with no
// question to answer. The page cancels the Escape keydown itself (no close
// request at all), and a close that comes another way brings the dialog back.
describe("Escape the browser would not hold (FX20)", () => {
  const STILL = "Your code is still needed - everything waits for it.";
  test("a second Escape in a row does nothing either: still asked, nothing said", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: { body: { status: "ok" } } });
    expect(asked().open).toBe(true);
    pressEscape();
    pressEscape({ held: false });
    await wait(200);
    expect(asked().open).toBe(true);
    expect(document.activeElement).toBe(field());
    expect(region("confirm-status")).toBe("");
    await sendCode("123456");
    expect(asked().open).toBe(false);
    expect(server.sent(ME)).toHaveLength(2);           // the paused request went on
  });

  test("closed anyway (the focus was outside it): back at once, saying the code is still needed", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: { body: { status: "ok" } } });
    document.activeElement.blur();
    pressEscape({ held: false });
    await wait(200);
    expect(asked().open).toBe(true);
    expect(document.activeElement).toBe(field());
    expect(region("confirm-status")).toBe(STILL);
    await sendCode("123456");
    expect(asked().open).toBe(false);
    expect(server.sent(ME)).toHaveLength(2);
  });
});

// A question already answered (review R2 (c), FX16 - the console's twin): a
// request sent BEFORE the last right code whose pause comes after it is
// covered by that code - it goes again once, nothing asked; one sent after it
// still asks. A second tab of the same sign-in: shown again while its question
// waits, the page asks ONE paused read again - a 200 means the other tab
// answered the code, and the question ends here too.
describe("a question another code has answered (FX16)", () => {
  const ASSIGNMENTS = "GET /api/portal/assignments";
  const POLICIES = "GET /api/portal/policies";
  const ok = { body: { status: "ok" } };
  function shownAgain(state = "visible") {
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    document.dispatchEvent(new Event("visibilitychange"));
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
  }

  test("a request sent before the right code, paused after it, goes again once - nothing is asked", async () => {
    const pages = employeePages();
    const late = deferred();
    await employee({ [ME]: [paused, pages[ME]], [ASSIGNMENTS]: [() => late.promise, pages[ASSIGNMENTS]],
                     [CONFIRM]: ok });
    expect(asked().open).toBe(true);
    await sendCode("123456");
    expect(asked().open).toBe(false);
    late.resolve(paused);                              // its pause is heard after the code
    await wait(200);
    expect(asked().open).toBe(false);
    expect(server.sent(ASSIGNMENTS)).toHaveLength(2);
    expect(server.sent(CONFIRM)).toHaveLength(1);
    expect(heading().textContent).toBe("My training");
  });

  test("a request sent after the right code still asks", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [POLICIES]: [pages[POLICIES], paused, pages[POLICIES]],
                     [CONFIRM]: ok });
    await sendCode("123456");
    expect(heading().textContent).toBe("My training");
    const later = page.App.api("/api/portal/policies");
    await wait(200);
    expect(asked().open).toBe(true);
    await sendCode("654321");
    expect(await later).toEqual([]);
    expect(server.sent(CONFIRM)).toHaveLength(2);
  });

  test("the tab shown again: ONE paused read is asked again - its 200 ends the question (another tab answered)",
    async () => {
      const pages = employeePages();
      const twice = (key) => [paused, pages[key]];
      await employee({ [ME]: twice(ME), [ASSIGNMENTS]: twice(ASSIGNMENTS), [POLICIES]: twice(POLICIES) });
      expect(asked().open).toBe(true);
      shownAgain();
      await wait(200);
      expect(asked().open).toBe(false);
      expect(heading().textContent).toBe("My training");
      for (const key of [ME, ASSIGNMENTS, POLICIES]) expect(server.sent(key)).toHaveLength(2);
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });

  // FX38: the read asked again is taken once, before it goes - another read
  // paused while it is on its way is not handed its answer.
  test("a read paused while the asked-again one is on its way gets its OWN answer, never that one's (FX38)",
    async () => {
      const pages = employeePages();
      const probe = deferred();
      const MINE = [{ id: "a1" }];
      const THEIRS = [{ id: "p1" }];
      await employee({ [ASSIGNMENTS]: [pages[ASSIGNMENTS], paused, () => probe.promise],
                       [POLICIES]: [pages[POLICIES], paused, { body: THEIRS }] });
      expect(heading().textContent).toBe("My training");
      const first = page.App.api("/api/portal/assignments");
      await wait(200);
      expect(asked().open).toBe(true);
      shownAgain();                                      // the assignments are asked again...
      await wait(0);
      expect(server.sent(ASSIGNMENTS)).toHaveLength(3);
      const second = page.App.api("/api/portal/policies");  // ...and meanwhile the policies come back paused
      await wait(200);
      expect(server.sent(POLICIES)).toHaveLength(2);
      probe.resolve({ body: MINE });                     // the other tab had answered: a 200
      await wait(200);
      expect(await first).toEqual(MINE);
      expect(await second).toEqual(THEIRS);              // its own answer - sent again for it
      expect(server.sent(ASSIGNMENTS)).toHaveLength(3);
      expect(server.sent(POLICIES)).toHaveLength(3);
      expect(server.sent(CONFIRM)).toHaveLength(0);
      expect(asked().open).toBe(false);
    });

  // RF1's twin: the read asked again carries this tab's account (X-Portal-As),
  // so a browser now signed in to another account answers 409 - its answer is
  // never handed to this tab's paused read.
  test("another account signed in at this browser meanwhile: the read asked again is refused, nothing drawn (RF1)",
    async () => {
      const pages = employeePages();
      const OTHER = { status: 409, body: { detail: "Another account is signed in.", code: "other_account" } };
      await employee({ [ASSIGNMENTS]: [pages[ASSIGNMENTS], paused, OTHER] });
      expect(heading().textContent).toBe("My training");
      let got = "waiting";
      page.App.api("/api/portal/assignments").then((d) => { got = d; }, (e) => { got = e; });
      await wait(200);
      expect(asked().open).toBe(true);
      shownAgain();
      await wait(200);
      const probe = server.sent(ASSIGNMENTS)[2];
      expect(probe.headers["X-Portal-As"]).toBe("u1");   // asked as THIS tab's account
      expect(got).toBe("waiting");                       // no other account's answer
      expect(server.sent(ASSIGNMENTS)).toHaveLength(3);
    });

  test("... still paused there: the question stays, and only one read was asked again", async () => {
    const pages = employeePages();
    let confirmed = false;                             // paused until the code comes here
    const until = (key) => () => (confirmed ? pages[key] : paused);
    await employee({ [ME]: until(ME), [ASSIGNMENTS]: until(ASSIGNMENTS), [POLICIES]: until(POLICIES),
                     [CONFIRM]: () => { confirmed = true; return ok; } });
    shownAgain();
    shownAgain();                                      // shown twice in a row: still one read
    await wait(200);
    expect(asked().open).toBe(true);
    expect(server.requests.filter((r) => [ME, ASSIGNMENTS, POLICIES].includes(r.key))).toHaveLength(4);
    await sendCode("123456");
    expect(heading().textContent).toBe("My training");
  });

  test("a step-up sent before the right code is not sent again either (N125) - and nothing is asked", async () => {
    const pages = employeePages();
    const late = deferred();
    const RENEW = "POST /api/portal/two-step/recovery-codes";
    await employee({ [ME]: [paused, pages[ME]], [RENEW]: [() => late.promise, { body: { recovery_codes: [] } }],
                     [CONFIRM]: ok });
    const renew = page.App.api("/api/portal/two-step/recovery-codes",
                               { method: "POST", body: { code: "100" }, oneTimeCode: true }).catch((e) => e);
    await wait(0);
    await sendCode("123456");
    late.resolve(paused);
    await wait(200);
    expect((await renew).code).toBe("not_resent");
    expect(server.sent(RENEW)).toHaveLength(1);
    expect(asked().open).toBe(false);
  });

  test("a paused write is never the one asked again: with only a write waiting, showing the tab sends nothing",
    async () => {
      const ACK = "POST /api/portal/policies/p1/ack";
      await employee({ [ACK]: [paused, { body: { status: "ok" } }], [CONFIRM]: ok });
      const acked = page.App.api("/api/portal/policies/p1/ack", { method: "POST" });
      await wait(200);
      expect(asked().open).toBe(true);
      shownAgain();
      await wait(200);
      expect(server.sent(ACK)).toHaveLength(1);
      expect(asked().open).toBe(true);
      await sendCode("123456");
      expect(await acked).toEqual({ status: "ok" });
      expect(server.sent(ACK)).toHaveLength(2);
    });

  test("the read asked again finds the sign-in ended: the signed-out screen says why", async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, signedOut("idle", "Ended for idling.")], [ASSIGNMENTS]: pages[ASSIGNMENTS],
                     [POLICIES]: pages[POLICIES], "POST /api/portal/auth/logout": { status: 204 } });
    shownAgain();
    await wait(200);
    expect(asked().open).toBe(false);
    expect(heading().textContent).toBe("You are signed out");
    expect(document.querySelector("#view p").textContent).toBe("Ended for idling.");
  });

  // since RS5 a tab shown again asks about its sign-in at once (back-forward.test.js): that check, and no read again
  test("hidden, or with nothing paused, showing the tab asks no paused read again - only the sign-in's check",
    async () => {
    const pages = employeePages();
    await employee({ [ME]: [paused, pages[ME]], [CONFIRM]: ok });
    shownAgain("hidden");
    await wait(200);
    expect(server.sent(ME)).toHaveLength(1);
    await sendCode("123456");
    const count = server.requests.length;
    shownAgain();
    await wait(200);
    expect(server.requests.slice(count).map((r) => r.key)).toEqual(["GET /api/portal/auth/session"]);
  });
});
