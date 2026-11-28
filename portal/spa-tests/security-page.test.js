// An employee's own Security page (Phase 7a, N17 - the console's Security
// panel for the portal; portal/app/routes_security.py): what signed in to the
// account in the last 90 days, from where and what the sign-in watch noticed -
// End for a sign-in waiting for its code, Forget for a device, and "This wasn't
// me". None asks for a code of its own (N11); on a network this sign-in has not
// used they wait for the code like every request (the user's Gate 2 answer A2).
// The server's words go in as text only.
import {
  NETWORK, deferred, employeePages, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait, buttonsIn
} from "./harness.js";

const T0 = Date.parse("2026-10-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const PAGE = "GET /api/portal/security";
const END = (id) => `POST /api/portal/security/sessions/${id}/end`;
const FORGET = (id) => `POST /api/portal/security/devices/${id}/forget`;
const WASNT_ME = "POST /api/portal/security/wasnt-me";
const AT = "2026-10-28T08:15:00+00:00";
const EARLY = "2026-09-02T07:05:00+00:00";
const HERE = { id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT };
const FULL = {
  sessions: [HERE],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: EARLY, last_seen_at: AT }],
  sign_ins: [{ browser: "Firefox", network: "203.0.113.0/24", at: AT, ended: null },
             { browser: "Chrome", network: null, at: EARLY, ended: "idle" }],
  events: [{ kind: "new_device", browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1 },
           { kind: "heavy_guessing", browser: null, network: "192.0.2.0/24", at: EARLY, count: 23 }],
  wrong_passwords: [{ browser: "curl", network: "192.0.2.0/24", at: AT, count: 7 },
                    { browser: null, network: null, at: EARLY, count: 1 }],
};
const EMPTY = { sessions: [HERE], unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] };
const NOW = "28 October 2026 at 08:15";
const THEN = "2 September 2026 at 07:05";
const REPORTED_HERE = "You said a sign-in wasn't you, so every sign-in to your account has ended - this one too. "
  + "Check your email for the link to choose a new password; it works for 1 hour. Then sign in with your new "
  + "password and your authenticator app.";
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

const button = (text, root = document.getElementById("view")) => buttonsIn(root)
  .find((b) => b.textContent.trim() === text);
async function tap(text, root) {
  const b = button(text, root);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();
  b.click();
  await wait(200);
}
// Forget asks first (Gate 2 C3): pressed, then "Yes, forget it" in its dialog when it opens
async function press(label) {
  await tap(label);
  const d = document.getElementById("forget-dlg");
  if (label === "Forget" && d && d.open) await tap("Yes, forget it", d);
}const section = (title) => [...document.querySelectorAll("#empbody section")]
  .find((s) => s.querySelector("h2").textContent === title);
const items = (title) => [...section(title).querySelectorAll("li")].map((li) => li.textContent.replace(/\s+/g, " ").trim());
// Signed in, on the dashboard; then its Security page.
async function securityPage(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [PAGE]: { body: FULL }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Security");
}

describe("the page", () => {
  test("is a page of the dashboard - the one shown is marked", async () => {
    await securityPage();
    const tabs = [...document.querySelectorAll("#sideNav button")];
    expect(tabs.map((b) => b.textContent.trim()))
      .toEqual(["My training", "Policies", "History", "Two-step sign-in", "Security"]);
    expect(tabs[4].getAttribute("aria-current")).toBe("page");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));   // the new page's h1 (N706)
    expect(document.querySelector("#view h1").textContent).toBe("Security");
    expect(document.title).toBe("Security - Awareness & Remediation Portal");
  });

  test("lists what signed in to the account, from where, and what was noticed", async () => {
    await securityPage();
    expect(items("Signed in now")).toEqual([`This sign-in Firefox, network 203.0.113.0/24. Signed in ${NOW}, `
      + `last used ${NOW}.`]);
    expect(items("Waiting for a code")).toEqual([`Waiting for the code Unknown browser, unknown network. `
      + `Password typed ${NOW}. End`]);
    expect(items("Devices")).toEqual([`Firefox Last seen ${NOW}, network 203.0.113.0/24. First seen ${THEN}. Forget`]);
    expect(items("Sign-ins")).toEqual([`${NOW} Firefox, network 203.0.113.0/24. Still signed in.`,
                                       `${THEN} Chrome, unknown network. Ended after a while without activity.`]);
    expect(items("What was noticed")).toEqual([`Signed in from a new device Firefox, network 203.0.113.0/24. ${NOW}.`,
      `Many wrong passwords within an hour (23 times) Unknown browser, network 192.0.2.0/24. ${THEN}.`]);
    expect(items("Wrong passwords")).toEqual([`7 wrong passwords From curl, network 192.0.2.0/24. ${NOW}.`,
                                              `1 wrong password From unknown browser, unknown network. ${THEN}.`]);
    const end = button("End");
    expect(document.getElementById(end.getAttribute("aria-describedby")).textContent)
      .toContain("Waiting for the code");
  });

  test("an empty list says so", async () => {
    await securityPage({ [PAGE]: { body: EMPTY } });
    expect(section("Waiting for a code").textContent).toContain("No sign-in is waiting for a code.");
    expect(section("Devices").textContent).toContain("No devices in the last 90 days.");
    expect(section("Sign-ins").textContent).toContain("No sign-ins in the last 90 days.");
    expect(section("What was noticed").textContent).toContain("Nothing was noticed in the last 90 days.");
    expect(section("Wrong passwords").textContent).toContain("No wrong passwords in the last 90 days.");
  });

  test("what the server sends is shown as text - never as markup", async () => {
    const evil = "<img src=x onerror=alert(1)>";
    await securityPage({ [PAGE]: { body: { ...EMPTY, devices: [{ id: "d1", browser: evil, network: evil,
                                                                   first_seen_at: EARLY, last_seen_at: AT }] } } });
    expect(document.querySelector("#empbody img")).toBeNull();
    expect(items("Devices")[0]).toContain(evil);
  });

  test("a page that cannot load says why - and Try again asks again", async () => {
    await securityPage({ [PAGE]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                                  { body: FULL }] });
    expect(region("oops")).toBe("Could not load your sign-ins: The server is busy - try again in a moment.");
    await tap("Try again");
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
    expect(items("Devices")).toHaveLength(1);
    expect(server.sent(PAGE)).toHaveLength(2);
  });

  // Phase 7a, FX29 (review SF4): an answer of the wrong shape (a proxy's login
  // page, an older or broken server) is "could not be loaded" - never a page
  // left on "Loading..." by an error nobody sees.
  const UNREADABLE = "Could not load your sign-ins: The portal sent an answer this page cannot read.";
  test.each([
    ["a list missing", { ...FULL, devices: undefined }],
    ["a list null", { ...FULL, events: null }],
    ["a list not a list", { ...FULL, sign_ins: "none" }],
    ["a list an object", { ...FULL, devices: {} }],
    ["the answer null", null],
    ["no lists at all - a page, not data", "<html>Sign in to the proxy</html>"],
    ["a row that is not a row", { ...FULL, wrong_passwords: [null] }],
  ])("an answer with %s: could not be loaded, and Try again shows the next good one (FX29)", async (_, body) => {
    await securityPage({ [PAGE]: [{ body }, { body: FULL }] });
    expect(region("oops")).toBe(UNREADABLE);
    expect(document.getElementById("sec-lists").textContent).toContain(UNREADABLE);
    expect(document.getElementById("sec-lists").textContent).not.toContain("Loading...");
    await tap("Try again");
    expect(items("Devices")).toHaveLength(1);
    expect(server.sent(PAGE)).toHaveLength(2);
  });

  const withEvent = (kind) => ({ body: { ...EMPTY, events: [{ kind, browser: "Firefox", network: null, at: AT,
                                                               count: 1 }] } });
  test.each([
    ["new_device", "Signed in from a new device"],
    ["new_network", "Signed in from a new network"],
    ["copied_device", "Signed in with a device cookie copied from another browser"],
    ["tries_used_up", "Your password was typed, then too many wrong codes"],
    ["code_lock", "Code checks were locked after too many wrong codes"],
    ["different_browser", "A sign-in was used from another browser and was ended"],
    ["network_code_failed", "Wrong codes were typed from a new network - the sign-in was ended"],
    ["wasnt_me", "You said a sign-in wasn't you"],
    ["device_forgotten", "A device was forgotten"],
    ["unfinished", "Your password was typed - then the sign-in stopped"],
    ["network_paused", "Your sign-in was asked for the code on a new network"],
    ["heavy_guessing", "Many wrong passwords within an hour"],
    ["wasnt_me_mail_failed", "The link to choose a new password could not be sent"],
    ["a_kind_from_a_later_version", "Something about your sign-ins was noticed"],
  ])("the event %s reads as words", async (kind, words) => {
    await securityPage({ [PAGE]: withEvent(kind) });
    expect(items("What was noticed")).toEqual([`${words} Firefox, unknown network. ${NOW}.`]);
  });

  // Gate 2, G2-F 2: the server says whether that sign-in can still be completed (`waiting`)
  const withWaiting = (kind, waiting) => {
    const answer = withEvent(kind);
    if (waiting !== undefined) answer.body.events[0].waiting = waiting;
    return answer;
  };
  test.each([
    [true, "Your password was typed - the sign-in is waiting for its code"],
    [false, "Your password was typed - then the sign-in stopped"],
    [undefined, "Your password was typed - then the sign-in stopped"],        // an older server: as before
  ])("a sign-in whose `waiting` is %s reads as it stands", async (waiting, words) => {
    await securityPage({ [PAGE]: withWaiting("unfinished", waiting) });
    expect(items("What was noticed")).toEqual([`${words} Firefox, unknown network. ${NOW}.`]);
  });

  test("only an unfinished sign-in can be waiting", async () => {
    await securityPage({ [PAGE]: withWaiting("network_paused", true) });
    expect(items("What was noticed")).toEqual([
      `Your sign-in was asked for the code on a new network Firefox, unknown network. ${NOW}.`]);
  });

  const endedBy = (ended) => ({ body: { ...EMPTY, sign_ins: [{ browser: "Firefox", network: null, at: AT, ended }] } });
  test.each([
    ["signed_out", "Signed out."],
    ["expired", "Ended - a sign-in lasts a limited time."],
    ["signed_in_elsewhere", "Ended by a newer sign-in."],
    ["password_changed", "Ended - the password was changed."],
    ["access_changed", "Ended - the account's access was changed."],
    ["removed", "Ended - the account was closed."],
    ["two_step_required", "Ended - two-step sign-in became required."],
    ["different_browser", "Ended - it was used from another browser."],
    ["reported", "Ended - you said a sign-in wasn't you."],
    ["ended_by_owner", "Ended from this page."],
    ["network_code_failed", "Ended - wrong codes from a new network."],
    ["a_reason_from_later", "Ended."],
  ])("a sign-in that ended %s says so", async (ended, words) => {
    await securityPage({ [PAGE]: endedBy(ended) });
    expect(items("Sign-ins")).toEqual([`${NOW} Firefox, unknown network. ${words}`]);
  });
});

describe("End and Forget", () => {
  test("End ends a sign-in waiting for its code: said, listed again, the focus on the page's heading", async () => {
    await securityPage({ [PAGE]: [{ body: FULL }, { body: { ...FULL, unfinished: [] } }],
                         [END("s2")]: { body: { status: "ended" } } });
    await tap("End");
    expect(server.sent(END("s2"))).toHaveLength(1);
    expect(server.sent(END("s2"))[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(region("say")).toBe("That sign-in has ended.");
    expect(items("Waiting for a code")).toEqual([]);
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
  });

  test("one that ended meanwhile: the server's sentence, and the lists again", async () => {
    const GONE = "No such sign-in or device of yours is still there.";
    await securityPage({ [PAGE]: [{ body: FULL }, { body: { ...FULL, unfinished: [] } }],
                         [END("s2")]: { status: 404, body: { detail: GONE } } });
    await tap("End");
    expect(region("oops")).toBe(GONE);
    expect(server.sent(PAGE)).toHaveLength(2);
    expect(items("Waiting for a code")).toEqual([]);
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
  });

  // Phase 7a, FX25 (review A6): a screen reader drops what is said just before
  // the focus moves - the sentence is said after it.
  test("one that ended meanwhile: the focus moves first, then the sentence is said (FX25)", async () => {
    const GONE = "No such sign-in or device of yours is still there.";
    const held = deferred();
    await securityPage({ [PAGE]: [{ body: FULL }, () => held.promise.then(() => ({ body: { ...FULL, unfinished: [] } }))],
                         [END("s2")]: { status: 404, body: { detail: GONE } } });
    await tap("End");                                     // the lists are on their way again
    expect(document.activeElement).toBe(button("End"));
    expect(region("oops")).toBe("");                      // nothing said before the focus moves
    held.resolve();
    await wait(0);
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
    expect(region("oops")).toBe("");                      // ... and a moment after it
    await wait(200);
    expect(region("oops")).toBe(GONE);
  });

  test("... and when the lists cannot be read again, both are said: the 404's words, then the failure (FX25, FX130)",
    async () => {
      const GONE = "No such sign-in or device of yours is still there.";
      await securityPage({ [PAGE]: [{ body: FULL }, { status: 503, body: { detail: "The server is busy." } }],
                           [END("s2")]: { status: 404, body: { detail: GONE } } });
      await tap("End");
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
      expect(region("oops")).toBe(`${GONE} Could not load your sign-ins: The server is busy.`);
    });

  // RF2: the success sentence is never said over the failure - it would empty the alert line; since FX130 (the
  // Activity review's way, FX110) the failure's one alert leads with it instead: what was done is never lost.
  const ENDED = "That sign-in has ended.";
  const FORGOTTEN = "That device is forgotten. Its next sign-in counts as a new device.";
  test.each([
    ["End", END("s2"), { status: "ended" }, ENDED],
    ["Forget", FORGET("d1"), { status: "forgotten" }, FORGOTTEN],
  ])("%s done, but the lists cannot be read again: what was done and the failure are said (FX130 - was RF2)",
    async (label, key, body, done) => {
      await securityPage({ [PAGE]: [{ body: FULL }, { status: 503, body: { detail: "The server is busy." } }],
                           [key]: { body } });
      await press(label);
      await wait(200);
      expect(server.sent(key)).toHaveLength(1);
      expect(region("oops")).toBe(`${done} Could not load your sign-ins: The server is busy.`);
      expect(region("say")).toBe("");
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
    });

  test("another refusal is said in the alert line, the lists stay (FX25)", async () => {
    await securityPage({ [END("s2")]: { status: 503, body: { detail: "The server is busy." } } });
    await tap("End");
    expect(region("oops")).toBe("The server is busy.");
    expect(server.sent(PAGE)).toHaveLength(1);
    expect(document.activeElement).toBe(button("End"));
  });

  test("one action at a time: while one is on its way, another waits", async () => {
    const held = deferred();
    await securityPage({ [END("s2")]: () => held.promise.then(() => ({ body: { status: "ended" } })),
                         [FORGET("d1")]: { body: { status: "forgotten" } } });
    await tap("End");
    await press("Forget");
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
    held.resolve();
    await wait(200);
    expect(region("say")).toBe("That sign-in has ended.");
  });

  test("Forget forgets a device and says what that means", async () => {
    await securityPage({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                         [FORGET("d1")]: { body: { status: "forgotten" } } });
    await press("Forget");
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
    expect(region("say")).toBe("That device is forgotten. Its next sign-in counts as a new device.");
    expect(items("Devices")).toEqual([]);
  });
});

describe("This wasn't me", () => {
  const POINTS = [
    "Every sign-in to your account ends - this one too.",
    "Your password stops working. A link to choose a new one goes to your email address - it works for 1 hour.",
    "Your unused recovery codes are cancelled.",
    "Every device is forgotten.",
    "Your administrators are told.",
  ];
  const dlg = () => document.getElementById("wasnt-dlg");

  test("a dialog says plainly what happens; Cancel and Escape close it, the focus comes back", async () => {
    await securityPage();
    await tap("This wasn't me");
    expect(dlg().open).toBe(true);
    expect(document.getElementById("wasnt-h").textContent).toBe("Report a sign-in that wasn't you?");
    expect([...dlg().querySelectorAll("li")].map((li) => li.textContent)).toEqual(POINTS);
    expect(dlg().textContent).toContain("Your authenticator app keeps working. Without it, an administrator must "
      + "reset your two-step sign-in before you can sign in again.");
    expect(document.activeElement).toBe(button("Cancel", dlg()));      // not the button that cannot be undone
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("This wasn't me"));
    await tap("This wasn't me");
    pressEscape();
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("This wasn't me"));
    expect(server.sent(WASNT_ME)).toHaveLength(0);
  });

  test("Yes: the employee is signed out, and the screen says what happened in the portal's own words", async () => {
    await securityPage({ [WASNT_ME]: { body: { status: "reported" } },
                         "POST /api/portal/auth/logout": { status: 204 } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    expect(server.sent(WASNT_ME)).toHaveLength(1);
    expect(server.sent(WASNT_ME)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(dlg().open).toBe(false);
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(document.querySelector("#view p").textContent).toBe(REPORTED_HERE);
  });

  // Phase 7a, FX27 (review SF2; N128): the answer says whether the reset link
  // went. Not sent: the report stands all the same - the screen says so, and
  // the way to a new link ("Forgot password?") is on it.
  const NOT_SENT = "You said a sign-in wasn't you, so every sign-in to your account has ended - this one too. "
    + "The link to choose a new password could not be sent just now - use \"Forgot password?\" in a few minutes. "
    + "Then sign in with your new password and your authenticator app.";
  test("the link sent: the screen says to check the email (FX27)", async () => {
    await securityPage({ [WASNT_ME]: { body: { status: "reported", link: "sent" } },
                         "POST /api/portal/auth/logout": { status: 204 } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", document.getElementById("wasnt-dlg"));
    expect(document.querySelector("#view p").textContent).toBe(REPORTED_HERE);
    expect(button("Forgot password?")).toBeUndefined();
    expect(region("oops")).toBe(REPORTED_HERE);
  });

  test("the link not sent: the report stands, and the screen says how to get a link (FX27)", async () => {
    await securityPage({ [WASNT_ME]: { body: { status: "reported", link: "not_sent" } },
                         "POST /api/portal/auth/logout": { status: 204 } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", document.getElementById("wasnt-dlg"));
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(document.querySelector("#view p").textContent).toBe(NOT_SENT);
    expect(region("oops")).toBe(NOT_SENT);
    await tap("Forgot password?");
    expect(document.querySelector("#view h1").textContent).toContain("Forgot your password");
    expect(document.querySelector("#view input[type=email]")).not.toBeNull();
  });

  test("a refusal stays in the dialog and the focus goes to it", async () => {
    await securityPage({ [WASNT_ME]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    expect(dlg().open).toBe(true);
    expect(region("wasnt-err")).toBe("The server is busy - try again in a moment.");
    expect(document.activeElement).toBe(document.getElementById("wasnt-err"));
  });
});

// A row action still on its way when the employee signs out (Phase 7a, FX13 -
// review REACT Q-C (2a)): the sign-out forgets it. After the next sign-in in
// the same tab End and Forget work at once - they did nothing, without a
// word, until the old answer came - and the old answer, when it comes, does
// nothing to the new sign-in's page.
describe("an action on its way at the sign-out (FX13)", () => {
  const LOGOUT = "POST /api/portal/auth/logout";
  async function signOutAndBack() {
    page.App.logout();
    await wait(200);
    expect(document.querySelector("#view h1").textContent).toBe("How would you like to continue?");
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
  }
  test("End works at once after the next sign-in", async () => {
    const held = deferred();
    await securityPage({ [END("s2")]: [() => held.promise, { body: { status: "ended" } }],
                         [LOGOUT]: { body: { status: "signed_out" } } });
    await tap("End");
    await signOutAndBack();
    await tap("End");
    expect(server.sent(END("s2"))).toHaveLength(2);
    expect(region("say")).toBe("That sign-in has ended.");
    held.resolve({ body: { status: "ended" } });
    await wait(200);
  });

  test("the old answer, when it comes, does nothing to the new sign-in's page", async () => {
    const held = deferred();
    await securityPage({ [END("s2")]: () => held.promise, [FORGET("d1")]: { body: { status: "forgotten" } },
                         [LOGOUT]: { body: { status: "signed_out" } } });
    await tap("End");
    await signOutAndBack();
    const asked = server.sent(PAGE).length;
    held.resolve({ body: { status: "ended" } });
    await wait(200);
    expect(server.sent(PAGE)).toHaveLength(asked);            // the lists are not read again for it
    expect(region("say")).toBe("");
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
    await press("Forget");                                        // and the new sign-in's own action still goes
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
  });
});

// On a network this sign-in has not used (the user's Gate 2 answer A2 - N126
// withdrawn): the portal pauses End, Forget and "This wasn't me" too; the page
// asks for the code (the pause of confirm-again.test.js), then sends each ONCE.
describe("on a network this sign-in has not used (Gate 2 A2)", () => {
  const CONFIRM = "POST /api/portal/auth/session/confirm";
  const LOGOUT = "POST /api/portal/auth/logout";
  const PAUSED = { status: 401, body: { code: "confirm_again", detail: "This sign-in is being used from a network "
    + "it has not used before. Type the code from your authenticator app to go on." } };
  const OK = { body: { status: "ok" } };
  const asked = () => document.getElementById("confirm-dlg");
  const field = () => document.getElementById("cc");
  const dlg = () => document.getElementById("wasnt-dlg");
  function sendCode(code = "123456") {
    field().value = code;
    field().focus();
    field().form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(200);
  }

  test.each([
    ["End", END("s2"), { status: "ended" }, "That sign-in has ended.", "unfinished"],
    ["Forget", FORGET("d1"), { status: "forgotten" }, "That device is forgotten. Its next sign-in counts as a new device.",
     "devices"],
  ])("%s: the code first, then it goes once - said, listed again, the focus on the heading",
    async (label, key, body, words, list) => {
      await securityPage({ [PAGE]: [{ body: FULL }, { body: { ...FULL, [list]: [] } }], [key]: [PAUSED, { body }],
                           [CONFIRM]: OK });
      await press(label);
      expect(asked().open).toBe(true);
      expect(document.activeElement).toBe(field());
      expect(server.sent(key)).toHaveLength(1);
      expect(region("say")).toBe("");
      await sendCode();
      expect(asked().open).toBe(false);
      expect(server.sent(CONFIRM)).toHaveLength(1);
      expect(server.sent(key)).toHaveLength(2);
      expect(server.sent(PAGE)).toHaveLength(2);
      expect(region("say")).toBe(words);
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
      await wait(1000);
      expect(server.sent(key)).toHaveLength(2);                 // once - never again
    });

  test("This wasn't me: the code is asked above its dialog, then the report goes once", async () => {
    await securityPage({ [WASNT_ME]: [PAUSED, { body: { status: "reported", link: "sent" } }], [CONFIRM]: OK,
                         [LOGOUT]: { status: 204 } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    expect(asked().open).toBe(true);
    expect(dlg().open).toBe(true);                              // it waits below the question
    expect(document.activeElement).toBe(field());
    pressEscape();                                              // the question's: neither closes
    expect(asked().open).toBe(true);
    expect(dlg().open).toBe(true);
    expect(document.activeElement).toBe(field());
    page.App.say("x");                                          // only the top dialog is read: the question
    await wait(200);
    expect(region("confirm-status")).toBe("x");
    expect(region("wasnt-status")).toBe("Reporting...");          // its own line, left as it was
    page.App.say("");
    expect(server.sent(WASNT_ME)).toHaveLength(1);
    await sendCode();
    expect(server.sent(CONFIRM)).toHaveLength(1);
    expect(server.sent(WASNT_ME)).toHaveLength(2);
    expect(asked().open).toBe(false);
    expect(dlg().open).toBe(false);
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(document.querySelector("#view p").textContent).toBe(REPORTED_HERE);
  });

  // the pause ended by a sign-out, or by the sign-in's end: the action is
  // forgotten (FX13) - after the next sign-in it goes at once, and nothing of
  // the old one is said or moved on that page (FX37, RF3)
  const signOut = async () => {
    [...asked().querySelectorAll("button")].find((b) => b.textContent === "Sign out").click();
    await wait(200);
  };
  const sessionEnds = async () => {
    page.App.ended("employee", { code: "idle", detail: "You were signed out." });
    await wait(200);
  };
  test.each([
    ["End", "a sign-out", signOut, END("s2"), { status: "ended" }],
    ["Forget", "a sign-out", signOut, FORGET("d1"), { status: "forgotten" }],
    ["End", "the sign-in's end", sessionEnds, END("s2"), { status: "ended" }],
    ["Forget", "the sign-in's end", sessionEnds, FORGET("d1"), { status: "forgotten" }],
  ])("%s waiting for the code, then %s: nothing of it is left for the next sign-in",
    async (label, _, end, key, body) => {
      await securityPage({ [key]: [PAUSED, { body }], [LOGOUT]: { body: { status: "signed_out" } } });
      await press(label);
      expect(asked().open).toBe(true);
      await end();
      expect(asked().open).toBe(false);
      page.App.enter("employee");
      await wait(200);
      await tap("Security");
      expect(region("say")).toBe("");
      expect(region("oops")).toBe("");
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
      expect(server.sent(key)).toHaveLength(1);                 // the paused one never went again
      await press(label);                                         // not busy: it goes at once
      expect(server.sent(key)).toHaveLength(2);
      expect(server.sent(CONFIRM)).toHaveLength(0);
    });

  test("This wasn't me waiting for the code, then a sign-out: the next sign-in's report goes at once", async () => {
    await securityPage({ [WASNT_ME]: [PAUSED, { status: 503, body: { detail: "The server is busy." } }],
                         [LOGOUT]: { body: { status: "signed_out" } } });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    expect(asked().open).toBe(true);
    await signOut();
    expect(asked().open).toBe(false);
    expect(dlg().open).toBe(false);
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
    expect(region("oops")).toBe("");
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    expect(server.sent(WASNT_ME)).toHaveLength(2);
    expect(region("wasnt-err")).toBe("The server is busy.");
  });
});

// Escape the browser would not hold (Phase 7a, FX20): Chrome and Edge closed
// the dialog at a second Escape in a row even while the report was on its
// way, and a refusal then went into the closed dialog - neither shown nor
// heard. The page cancels the Escape keydown itself; a refusal that finds the
// dialog closed anyway is said in the page.
describe("This wasn't me: Escape the browser would not hold (FX20)", () => {
  const dlg = () => document.getElementById("wasnt-dlg");
  const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
  test("while the report is on its way, a second Escape in a row leaves the dialog open", async () => {
    const held = deferred();
    await securityPage({ [WASNT_ME]: () => held.promise });
    await tap("This wasn't me");
    await tap("Yes, it wasn't me", dlg());
    pressEscape();
    pressEscape({ held: false });
    expect(dlg().open).toBe(true);
    held.resolve(BUSY);
    await wait(200);
    expect(region("wasnt-err")).toBe("The server is busy - try again in a moment.");
    expect(document.activeElement).toBe(document.getElementById("wasnt-err"));
  });

  test("closed anyway while it is on its way (the focus was outside it): a refusal is said in the page",
    async () => {
      const held = deferred();
      await securityPage({ [WASNT_ME]: () => held.promise });
      await tap("This wasn't me");
      await tap("Yes, it wasn't me", dlg());
      document.activeElement.blur();
      pressEscape({ held: false });
      expect(dlg().open).toBe(false);
      held.resolve(BUSY);
      await wait(200);
      expect(region("oops")).toBe("The server is busy - try again in a moment.");
    });
});

// Forget asks first (the user's Gate 2 answer C3 - N101 amended): a native
// <dialog> like "This wasn't me"; End stays one click.
describe("Forget asks first (Gate 2 C3)", () => {
  const ROW = `Firefox Last seen ${NOW}, network 203.0.113.0/24. First seen ${THEN}.`;
  const SAID = [
    "Its next sign-in counts as a new device, and you get an email about it (at most one a day for the same "
      + "browser).",
    "A sign-in running on it now is not ended.",
  ];
  const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." } };
  const GONE = "No such sign-in or device of yours is still there.";
  const FORGOTTEN = "That device is forgotten. Its next sign-in counts as a new device.";
  const dlg = () => document.getElementById("forget-dlg");
  async function asking(routes) {
    await securityPage(routes);
    await tap("Forget");
  }

  test("Forget opens a dialog that says which device and what happens - nothing is sent yet", async () => {
    await asking();
    expect(dlg().open).toBe(true);
    expect(document.getElementById("forget-h").textContent).toBe("Forget this device?");
    expect(dlg().getAttribute("aria-labelledby")).toBe("forget-h");
    expect(dlg().getAttribute("aria-describedby")).toBe("forget-p");
    const p = document.getElementById("forget-p");
    expect(p.querySelector("p").textContent.replace(/\s+/g, " ").trim()).toBe(ROW);
    expect([...p.querySelectorAll("li")].map((li) => li.textContent)).toEqual(SAID);
    expect(p.textContent).toContain("This cannot be undone.");
    expect([...dlg().querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Cancel", "Yes, forget it"]);
    expect(document.activeElement).toBe(button("Cancel", dlg()));
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
  });

  test("Cancel and Escape close it: nothing sent, the focus back on the row's Forget", async () => {
    await asking();
    await tap("Cancel", dlg());
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Forget"));
    await tap("Forget");
    pressEscape();
    expect(dlg().open).toBe(false);
    expect(document.activeElement).toBe(button("Forget"));
    pressEscape();                                    // a second Escape, nothing open: nothing happens
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
    expect(items("Devices")).toHaveLength(1);
  });

  test("Yes: one request; the dialog closes, the lists again, what was done is said, the focus on the heading",
    async () => {
      await asking({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                     [FORGET("d1")]: { body: { status: "forgotten" } } });
      await tap("Yes, forget it", dlg());
      expect(server.sent(FORGET("d1"))).toHaveLength(1);
      expect(server.sent(FORGET("d1"))[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
      expect(dlg().open).toBe(false);
      expect(server.sent(PAGE)).toHaveLength(2);
      expect(region("say")).toBe(FORGOTTEN);
      expect(items("Devices")).toEqual([]);
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
    });

  test("while it is on its way: busy - a second press, Cancel, Escape twice send and close nothing", async () => {
    const held = deferred();
    await asking({ [FORGET("d1")]: () => held.promise });
    await tap("Yes, forget it", dlg());
    const yes = document.getElementById("forget-yes");
    expect(yes.textContent).toBe("Forgetting...");
    expect(yes.getAttribute("aria-disabled")).toBe("true");
    await tap("Forgetting...", dlg());
    await tap("Cancel", dlg());
    pressEscape();
    pressEscape({ held: false });
    expect(dlg().open).toBe(true);
    expect(server.sent(FORGET("d1"))).toHaveLength(1);
    held.resolve({ body: { status: "forgotten" } });
    await wait(200);
    expect(dlg().open).toBe(false);
    expect(region("say")).toBe(FORGOTTEN);
  });

  test.each([
    ["busy (503)", BUSY, "The server is busy - try again in a moment."],
    ["no answer at all", "NETWORK", "The portal did not answer - try again."],
  ])("%s: the dialog stays, says why with the focus on it - and Yes can be pressed again", async (_, answer, words) => {
    const first = answer === "NETWORK" ? NETWORK : answer;
    await asking({ [FORGET("d1")]: [first, { body: { status: "forgotten" } }] });
    await tap("Yes, forget it", dlg());
    expect(dlg().open).toBe(true);
    expect(region("forget-err")).toBe(words);
    expect(document.activeElement).toBe(document.getElementById("forget-err"));
    expect(document.getElementById("forget-yes").textContent).toBe("Yes, forget it");
    expect(document.getElementById("forget-yes").hasAttribute("aria-disabled")).toBe(false);
    expect(server.sent(PAGE)).toHaveLength(1);
    await tap("Yes, forget it", dlg());
    expect(server.sent(FORGET("d1"))).toHaveLength(2);
    expect(region("say")).toBe(FORGOTTEN);
  });

  test("closed anyway while on its way (the focus was outside it): a refusal is said in the page", async () => {
    const held = deferred();
    await asking({ [FORGET("d1")]: () => held.promise });
    await tap("Yes, forget it", dlg());
    document.activeElement.blur();
    pressEscape({ held: false });
    expect(dlg().open).toBe(false);
    held.resolve(BUSY);
    await wait(200);
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
  });

  test("gone already (404): the dialog closes, the lists again, the focus on the heading, then the sentence",
    async () => {
      await asking({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                     [FORGET("d1")]: { status: 404, body: { detail: GONE } } });
      await tap("Yes, forget it", dlg());
      expect(dlg().open).toBe(false);
      expect(server.sent(PAGE)).toHaveLength(2);
      expect(items("Devices")).toEqual([]);
      expect(document.activeElement).toBe(document.getElementById("sec-title"));
      expect(region("oops")).toBe(GONE);
    });

  test("End stays one click", async () => {
    await securityPage({ [END("s2")]: { body: { status: "ended" } } });
    await tap("End");
    expect(server.sent(END("s2"))).toHaveLength(1);
    expect(document.querySelector("dialog[open]")).toBeNull();
  });

  test("Forget waits while an End is on its way - no dialog opens", async () => {
    const held = deferred();
    await securityPage({ [END("s2")]: () => held.promise.then(() => ({ body: { status: "ended" } })) });
    await tap("End");
    await tap("Forget");
    expect(dlg() && dlg().open).toBeFalsy();
    held.resolve();
    await wait(200);
    expect(server.sent(FORGET("d1"))).toHaveLength(0);
  });

  test("on a new network: the code question above it, then the Forget goes once", async () => {
    const PAUSED = { status: 401, body: { code: "confirm_again", detail: "Type the code." } };
    await asking({ [PAGE]: [{ body: FULL }, { body: { ...FULL, devices: [] } }],
                   [FORGET("d1")]: [PAUSED, { body: { status: "forgotten" } }],
                   "POST /api/portal/auth/session/confirm": { body: { status: "ok" } } });
    await tap("Yes, forget it", dlg());
    const asked = document.getElementById("confirm-dlg");
    expect(asked.open).toBe(true);
    expect(dlg().open).toBe(true);                              // below the question
    expect(document.activeElement).toBe(document.getElementById("cc"));
    pressEscape();
    expect(asked.open).toBe(true);
    expect(dlg().open).toBe(true);
    const cc = document.getElementById("cc");
    cc.value = "123456";
    cc.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(200);
    expect(server.sent(FORGET("d1"))).toHaveLength(2);
    expect(asked.open).toBe(false);
    expect(dlg().open).toBe(false);
    expect(region("say")).toBe(FORGOTTEN);
    await wait(1000);
    expect(server.sent(FORGET("d1"))).toHaveLength(2);
  });

  test("on its way at the sign-out: forgotten - the next sign-in's Forget asks and goes at once, the old answer "
    + "does nothing", async () => {
    const held = deferred();
    await asking({ [FORGET("d1")]: [() => held.promise, { body: { status: "forgotten" } }],
                   "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    await tap("Yes, forget it", dlg());
    page.App.logout();
    await wait(200);
    expect(dlg().open).toBe(false);
    page.App.enter("employee");
    await wait(200);
    await tap("Security");
    const asked = server.sent(PAGE).length;
    held.resolve({ body: { status: "forgotten" } });
    await wait(200);
    expect(server.sent(PAGE)).toHaveLength(asked);
    expect(region("say")).toBe("");
    expect(document.activeElement).toBe(document.getElementById("sec-title"));
    await tap("Forget");
    expect(dlg().open).toBe(true);
    expect(document.getElementById("forget-yes").textContent).toBe("Yes, forget it");
    await tap("Yes, forget it", dlg());
    expect(server.sent(FORGET("d1"))).toHaveLength(2);
    expect(region("say")).toBe(FORGOTTEN);
  });
});