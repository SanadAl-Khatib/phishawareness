// An employee's sign-in in two steps (Phase 6c step 7; decision "2FA"): the
// password, then the code the authenticator app shows - or one of the
// recovery codes - and, for an account without an authenticator, setting one
// up (the QR code, the key, a code the app made), after which the recovery
// codes are shown once and the dashboard waits until they are saved. The
// unfinished sign-in is the server's (its own cookie pair); the page keeps the
// proof of the sign-in IT began and sends that with every second step.
import {
  deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const CODE = "POST /api/portal/auth/login/code";
const CANCEL = "POST /api/portal/auth/login/cancel";
const START = "POST /api/portal/auth/totp/start";
const CONFIRM = "POST /api/portal/auth/totp/confirm";
const EMAIL = "ann@example.test";
const ME = { id: "u1", email: EMAIL, status: "active", outstanding_count: 0, unacked_policies: 0,
             needs_inperson: false, risk: { band: "Low", hrs: 10 } };
const UNTIL = new Date(T0 + 8 * 3600_000).toISOString();
const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
               "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const START_AGAIN = "This sign-in has ended - sign in again with your password.";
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
  delete navigator.clipboard;
});

const step = (next, minutes = next === "code" ? 5 : 30) => ({
  next, email: EMAIL, expires_at: new Date(T0 + minutes * 60_000).toISOString().replace("Z", "+00:00") });
// The password step's answer: the server sets the unfinished sign-in's
// cookies with it (the CSRF one is readable) - here before the body arrives.
const begins = (next, proof = "proof-1") => () => {
  document.cookie = `portal_pending_csrf=${proof}; path=/`;
  return { body: step(next) };
};
const signedIn = (more = {}) => ({ body: { user: ME, signed_in_until: UNTIL, ...more } });
const refused = (status, code, detail, more = {}) => ({ status, body: { detail, code, ...more } });

function submit(values = {}) {
  for (const [id, value] of Object.entries(values)) document.getElementById(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
const h2 = () => document.querySelector("#view h2");
const button = (text) => [...document.querySelectorAll("#view button, #sideNav button")].find((b) => b.textContent.trim() === text);
const tap = (text) => { button(text).click(); return wait(200); };
const field = (id) => document.getElementById(id);

// The employee's sign-in form, then the password step answered `next`.
async function passwordStep(next, routes = {}) {
  server = portalServer({ [EMP_SESSION]: [signedOut(), session()], [LOGIN]: begins(next),
                          ...employeePages(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
}

describe("the code step", () => {
  test("follows a right password: its heading has the focus, it names the account and the deadline", async () => {
    await passwordStep("code");
    expect(h2().textContent).toBe("Enter your code");
    expect(document.activeElement).toBe(h2());
    expect(document.title).toBe("Enter your code - Awareness & Remediation Portal");
    expect(field("cs-intro").textContent).toBe(`Signing in as ${EMAIL}. Open your authenticator app and type `
      + "the 6-digit code it shows for Awareness Portal.");
    // until when: with the field, where it is read out (the console's review FX6)
    expect(field("cs-deadline").textContent).toBe("Finish by 09:05 - after that, sign in again with your password.");
    expect(field("cs").getAttribute("aria-describedby")).toBe("cs-error cs-deadline");
    expect(document.querySelector('label[for="cs"]').textContent).toBe("Code from your authenticator app");
    expect(field("cs").getAttribute("autocomplete")).toBe("one-time-code");
    expect(field("cs").getAttribute("inputmode")).toBe("numeric");
    expect(page.App.state.empUser).toBeNull();            // nobody is signed in yet
    expect(region("say")).toBe("");                       // "Signing in..." is over
    expect(field("cs-intro").classList.contains("addr")).toBe(true);   // breaks anywhere at 320 px (FX12)
  });

  test("sends the code with the proof of the sign-in this page began - not a newer one's", async () => {
    await passwordStep("code", { [CODE]: signedIn() });
    // another tab begins another sign-in: the browser's cookie changes
    document.cookie = "portal_pending_csrf=proof-2; path=/";
    await submit({ cs: " 123 456 " });
    const [sent] = server.sent(CODE);
    expect(sent.json()).toEqual({ code: " 123 456 " });
    expect(sent.headers["X-CSRF-Token"]).toBe("proof-1");
    expect(sent.headers["X-Portal-As"]).toBeUndefined();
  });

  test("a right code signs in: the dashboard, its heading focused, the header names the account", async () => {
    await passwordStep("code", { [CODE]: signedIn({ recovery_codes_left: null }) });
    await submit({ cs: "123456" });
    expect(h2().textContent).toBe("My training dashboard");
    expect(document.activeElement).toBe(h2());
    expect(document.getElementById("who").textContent).toBe(EMAIL);
    expect(region("say")).toBe("Signed in.");
  });

  test("a wrong code is said at the field, with the tries left - and the field is emptied for the next one", async () => {
    await passwordStep("code", { [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 4 }) });
    await submit({ cs: "000000" });
    const said = `${WRONG} 4 tries left.`;
    expect(field("cs-error").textContent).toBe(said);
    expect(field("cs").getAttribute("aria-invalid")).toBe("true");
    expect(field("cs").value).toBe("");
    expect(region("oops")).toBe(said);
    expect(document.activeElement).toBe(field("cs"));
    expect(h2().textContent).toBe("Enter your code");    // never "You are signed out"
  });

  test("one try left is said in the singular", async () => {
    await passwordStep("code", { [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 1 }) });
    await submit({ cs: "000000" });
    expect(region("oops")).toBe(`${WRONG} 1 try left.`);
  });

  test("a recovery code instead: its own label, hint and keyboard - the focus goes to the field", async () => {
    await passwordStep("code");
    await tap("Use a recovery code");
    expect(document.querySelector('label[for="cs"]').textContent).toBe("Recovery code");
    expect(field("cs-intro").textContent).toBe(`Signing in as ${EMAIL}. Type one of your recovery codes `
      + "instead of the code from your authenticator app.");
    expect(field("cs-hint").textContent).toBe("One of the codes you saved when you set up two-step sign-in. "
      + "Each works once.");
    expect(field("cs").getAttribute("aria-describedby")).toBe("cs-hint cs-error cs-deadline");
    expect(field("cs").getAttribute("autocomplete")).toBe("off");
    expect(field("cs").getAttribute("autocapitalize")).toBe("characters");
    expect(field("cs").hasAttribute("inputmode")).toBe(false);
    expect(document.activeElement).toBe(field("cs"));
    await tap("Use your authenticator app");
    expect(document.querySelector('label[for="cs"]').textContent).toBe("Code from your authenticator app");
  });

  test("a wrong recovery code is said in its own words and stays, to be corrected", async () => {
    await passwordStep("code", { [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 3 }) });
    await tap("Use a recovery code");
    await submit({ cs: "AAAA-BBBB-CX" });
    expect(region("oops")).toBe("That recovery code is not right - check it and type it again. 3 tries left.");
    expect(field("cs").value).toBe("AAAA-BBBB-CX");
  });

  test("signed in with a recovery code: how many are left, and from two down the advice", async () => {
    await passwordStep("code", { [CODE]: signedIn({ recovery_codes_left: 2 }) });
    await tap("Use a recovery code");
    await submit({ cs: "AAAA-BBBB-CC" });
    expect(h2().textContent).toBe("My training dashboard");
    expect(region("say")).toBe("Signed in with a recovery code. You have 2 recovery codes left. Make new ones "
      + "under \"Two-step sign-in\" - without one, a lost phone locks you out until an administrator resets "
      + "your two-step sign-in.");
  });

  test("a locked account: from when codes are checked again - today the time", async () => {
    await passwordStep("code", { [CODE]: refused(429, "locked", LOCKED, { until: "2026-10-10T09:15:00+00:00" }) });
    await submit({ cs: "000000" });
    expect(region("oops")).toBe(`${LOCKED} Try again after 09:15.`);
    expect(field("cs-error").textContent).toBe("");                 // not about what was typed (A3)
    expect(field("cs").getAttribute("aria-invalid")).toBeNull();
    expect(document.activeElement).toBe(field("cs"));
  });

  test("a lock that ends on another day says the date too", async () => {
    await passwordStep("code", { [CODE]: refused(429, "locked", LOCKED, { until: "2026-10-11T08:00:00+00:00" }) });
    await submit({ cs: "000000" });
    expect(region("oops")).toContain("Try again after 11 October 2026");
    expect(region("oops")).toContain("08:00");
  });

  test("a sign-in that is over goes back to the password - the address kept, the server's sentence said", async () => {
    await passwordStep("code", { [CODE]: refused(401, "start_again", START_AGAIN) });
    await submit({ cs: "000000" });
    expect(h2().textContent).toBe("Sign in");
    expect(field("le").value).toBe(EMAIL);
    expect(region("oops")).toBe(START_AGAIN);
    expect(document.activeElement).toBe(h2());
  });

  test("a sign-in another tab replaced: the password again, in the page's own words", async () => {
    await passwordStep("code", { [CODE]: refused(403, "not_this_sign_in", "This is not the sign-in ...") });
    await submit({ cs: "123456" });
    expect(h2().textContent).toBe("Sign in");
    expect(region("oops")).toBe("Another sign-in was started in this browser, so this one cannot go on - sign "
      + "in again with your password.");
  });

  test("no answer: said at the field, the code stays", async () => {
    await passwordStep("code", { [CODE]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } });
    await submit({ cs: "123456" });
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
    expect(field("cs").value).toBe("123456");
  });

  test("\"Use another account\" gives the sign-in up first, then the empty password form", async () => {
    await passwordStep("code", { [CANCEL]: { body: { status: "cancelled" } } });
    await tap("Use another account");
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(h2().textContent).toBe("Sign in");
    expect(field("le").value).toBe("");
  });

  test("... and offers the password form only once the server has answered (its answer clears the cookies)", async () => {
    const held = deferred();
    await passwordStep("code", { [CANCEL]: () => held.promise });
    await tap("Use another account");
    expect(h2().textContent).toBe("Enter your code");
    held.resolve({ body: { status: "cancelled" } });
    await wait(0);
    expect(h2().textContent).toBe("Sign in");
  });

  test("a refusal leaves the focus where the person moved it meanwhile", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise });
    field("cs").value = "000000";
    field("cs").focus();
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(0);
    button("Use another account").focus();
    held.resolve(refused(401, "wrong_code", WRONG, { tries_left: 4 }));
    await wait(200);
    expect(document.activeElement).toBe(button("Use another account"));
    expect(region("oops")).toBe(`${WRONG} 4 tries left.`);
  });

  test("without a code nothing is sent and the field says what is missing", async () => {
    await passwordStep("code");
    await submit({ cs: "   " });
    expect(server.sent(CODE)).toEqual([]);
    expect(field("cs-error").textContent).toBe("Enter the code from your authenticator app.");
  });
});

describe("setting two-step sign-in up", () => {
  test("asks for the key with the proof and shows it: the steps, the QR code, the key", async () => {
    await passwordStep("set_up", { [START]: { body: KEY } });
    expect(h2().textContent).toBe("Set up two-step sign-in");
    expect(document.activeElement).toBe(h2());
    expect(server.sent(START)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(document.querySelector("#view p").textContent).toBe(`Signing in as ${EMAIL}. Every account signs in `
      + "with its password and a code from an authenticator app - this account has none yet. Finish by 09:30 - "
      + "after that, sign in again with your password.");
    expect(document.querySelector("#view p").classList.contains("addr")).toBe(true);   // FX12
    expect(document.body.textContent).toContain("desktop authenticator app");
    expect(document.body.textContent).toContain("If the app still has an Awareness Portal entry from an earlier try");
    expect(field("su-key").textContent).toBe("JBSW Y3DP EHPK 3PXP");
    expect(document.querySelector('label[for="su"]').textContent).toBe("Code the app shows");
    // the deadline with the field too - tabbing from "Copy key" to it, it is heard (6c review A8)
    expect(field("su").getAttribute("aria-describedby")).toBe("su-error su-deadline");
    expect(field("su-deadline").textContent).toBe("Finish by 09:30 - after that, sign in again with your password.");
  });

  test("the QR code is drawn from the rows: dark on light, inside a light border of four modules", async () => {
    await passwordStep("set_up", { [START]: { body: KEY } });
    const svg = document.querySelector("#view svg.qr");
    expect(svg.getAttribute("role")).toBe("img");
    expect(svg.getAttribute("aria-label")).toBe("QR code with this account's key for the authenticator app - "
      + "the same key is written below");
    expect(svg.getAttribute("viewBox")).toBe("0 0 11 11");
    const rect = svg.querySelector("rect");
    expect([rect.getAttribute("width"), rect.getAttribute("fill")]).toEqual(["11", "#fff"]);
    const path = svg.querySelector("path");
    expect(path.getAttribute("fill")).toBe("#000");
    // "101" / "010" / "111": one rectangle per run of dark modules, moved in by the border
    expect(path.getAttribute("d")).toBe("M4 4h1v1h-1zM6 4h1v1h-1zM5 5h1v1h-1zM4 6h3v1h-3z");
  });

  test("\"Copy key\" copies it without the spaces and says so", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await passwordStep("set_up", { [START]: { body: KEY } });
    await tap("Copy key");
    expect(writeText).toHaveBeenCalledWith("JBSWY3DPEHPK3PXP");
    expect(region("say")).toBe("Key copied.");
  });

  test("a key that cannot be copied: said, with the way round", async () => {
    Object.defineProperty(navigator, "clipboard", { value: { writeText: async () => { throw new Error("no"); } },
                                                    configurable: true });
    await passwordStep("set_up", { [START]: { body: KEY } });
    await tap("Copy key");
    expect(region("say")).toBe("Could not copy it - select the key and copy it yourself.");
  });

  test("a code the app made: signed in, the recovery codes shown - and the dashboard waits for them", async () => {
    await passwordStep("set_up", { [START]: { body: KEY }, [CONFIRM]: signedIn({ recovery_codes: CODES }) });
    await submit({ su: "123456" });
    expect(server.sent(CONFIRM)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "123456" });
    expect(h2().textContent).toBe("Save your recovery codes");
    expect(document.activeElement).toBe(h2());
    expect(document.getElementById("who").textContent).toBe(EMAIL);     // signed in
    expect(document.querySelector("#view h2 + p").classList.contains("addr")).toBe(true);   // FX12
    const list = document.querySelector("#view ul.codes");
    expect(list.getAttribute("aria-label")).toBe("Recovery codes");
    expect([...list.querySelectorAll("li")].map((li) => li.textContent)).toEqual(CODES);
    expect(server.sent("GET /api/portal/me")).toEqual([]);             // nothing else opened yet
    await tap("I have saved them");
    expect(h2().textContent).toBe("My training dashboard");
    expect(document.activeElement).toBe(h2());
    expect(region("say")).toBe("Signed in.");
  });

  test("the codes can be copied, one per line", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await passwordStep("set_up", { [START]: { body: KEY }, [CONFIRM]: signedIn({ recovery_codes: CODES }) });
    await submit({ su: "123456" });
    await tap("Copy");
    expect(writeText).toHaveBeenCalledWith(CODES.join("\n"));
    expect(region("say")).toBe("Copied.");
  });

  test("the codes can be saved as a text file - and the page says what it did", async () => {
    const files = [];
    URL.createObjectURL = vi.fn((blob) => { files.push(blob); return "blob:codes"; });
    URL.revokeObjectURL = vi.fn();
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function noNavigation() {
      clicked.anchor = { href: this.getAttribute("href"), download: this.getAttribute("download") };
    });
    try {
      await passwordStep("set_up", { [START]: { body: KEY }, [CONFIRM]: signedIn({ recovery_codes: CODES }) });
      await submit({ su: "123456" });
      await tap("Download as a text file");
      expect(clicked.anchor).toEqual({ href: "blob:codes", download: "awareness-portal-recovery-codes.txt" });
      const text = await files[0].text();
      expect(text).toContain(`Awareness Portal recovery codes for ${EMAIL}`);
      for (const code of CODES) expect(text).toContain(`\r\n${code}\r\n`);
      expect(region("say")).toBe("Download started - check that awareness-portal-recovery-codes.txt was saved.");
      expect(URL.revokeObjectURL).not.toHaveBeenCalled();
      await wait(60_000);
      expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:codes");
    } finally {
      delete URL.createObjectURL;
      delete URL.revokeObjectURL;
    }
  });

  test("a wrong code: said at the field with the tries left, the field emptied", async () => {
    await passwordStep("set_up", { [START]: { body: KEY },
                                   [CONFIRM]: refused(401, "wrong_code", WRONG, { tries_left: 2 }) });
    await submit({ su: "000000" });
    expect(field("su-error").textContent).toBe(`${WRONG} 2 tries left.`);
    expect(field("su").value).toBe("");
    expect(document.activeElement).toBe(field("su"));
  });

  test("a key that is no longer the one waiting: said in the page's words, and the waiting one is shown", async () => {
    const other = { ...KEY, secret: "ZZZZ YYYY XXXX WWWW" };
    await passwordStep("set_up", { [START]: [{ body: KEY }, { body: other }],
                                   [CONFIRM]: refused(409, "no_secret", "There is nothing to confirm yet ...") });
    await submit({ su: "123456" });
    expect(region("oops")).toBe("This key is no longer the one waiting - another sign-in to this account asked "
      + "for a new one. Delete the entry you just added in the app, scan the QR code shown now, and type the code "
      + "the app then shows.");
    expect(field("su").value).toBe("");
    expect(field("su-key").textContent).toBe("ZZZZ YYYY XXXX WWWW");
    expect(field("su-error").textContent).toContain("no longer the one waiting");
  });

  test("a waiting key that could not be fetched while the field had the focus: \"Try again\" gets it (review A6)", async () => {
    await passwordStep("set_up", { [START]: [{ body: KEY }, { status: 503, body: { detail: "The server is busy - try again in a moment." } }],
                                   [CONFIRM]: refused(409, "no_secret", "There is nothing to confirm yet ...") });
    await submit({ su: "123456" });
    expect(field("su")).toBeNull();
    expect(document.activeElement).toBe(button("Try again"));
  });

  test("a key that could not be fetched: said, and \"Try again\" asks again", async () => {
    await passwordStep("set_up", { [START]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                                             { body: KEY }] });
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
    expect(field("su")).toBeNull();
    expect(document.activeElement).toBe(h2());          // the focus was not in the box: it stays (A6)
    button("Try again").focus();                          // as a real click does
    await tap("Try again");
    expect(field("su-key").textContent).toBe("JBSW Y3DP EHPK 3PXP");
    // the button went with the message: the focus was handed to the heading
    expect(document.activeElement).toBe(h2());
    expect(server.sent(START)).toHaveLength(2);
  });

  test("a sign-in that is over while the key is asked for: the password again", async () => {
    await passwordStep("set_up", { [START]: refused(401, "start_again", START_AGAIN) });
    expect(h2().textContent).toBe("Sign in");
    expect(region("oops")).toBe(START_AGAIN);
  });
});

describe("a reload in the middle of a sign-in", () => {
  async function reload(answer, routes = {}) {
    server = portalServer({ [STATE]: answer, ...employeePages(), ...routes });
    page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-9" } });
    page.App.boot();
    await wait(200);
  }

  test("takes the sign-in up where it was - with the proof the browser holds", async () => {
    await reload({ body: step("code") });
    expect(h2().textContent).toBe("Enter your code");
    expect(document.activeElement).toBe(h2());
    server.on(CODE, refused(401, "wrong_code", WRONG, { tries_left: 4 }));
    await submit({ cs: "000000" });
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("proof-9");
  });

  test("the proof is the cookie read BEFORE asking - another tab may begin a sign-in while the answer comes", async () => {
    await reload(() => {
      document.cookie = "portal_pending_csrf=proof-10; path=/";
      return { body: step("code") };
    }, { [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 4 }) });
    await submit({ cs: "000000" });
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("proof-9");
  });

  test("\"I'm an employee\" takes an unfinished sign-in up too", async () => {
    server = portalServer({ [EMP_SESSION]: signedOut(), [STATE]: { body: step("code") } });
    page = loadPortal();
    page.App.boot();
    expect(h2().textContent).toBe("How would you like to continue?");
    document.cookie = "portal_pending_csrf=proof-3; path=/";       // another tab began one
    page.App.enter("employee");
    await wait(200);
    expect(h2().textContent).toBe("Enter your code");
  });

  test("a set-up goes on at the set-up", async () => {
    await reload({ body: step("set_up") }, { [START]: { body: KEY } });
    expect(h2().textContent).toBe("Set up two-step sign-in");
    expect(server.sent(START)[0].headers["X-CSRF-Token"]).toBe("proof-9");
  });

  test("a sign-in that is over: the password form, saying why", async () => {
    await reload(refused(401, "start_again", START_AGAIN));
    expect(h2().textContent).toBe("Sign in");
    expect(region("oops")).toBe(START_AGAIN);
  });

  test("no answer: said, with a way on", async () => {
    await reload([{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                  { body: step("code") }]);
    expect(h2().textContent).toBe("Your sign-in could not be checked");
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
    await tap("Try again");
    expect(h2().textContent).toBe("Enter your code");
  });
});

test("the upgrade's signed-out screen says the server's sentence", async () => {
  const why = "Two-step sign-in is now required - sign in again to set it up.";
  server = portalServer({ [EMP_SESSION]: signedOut("two_step_required", why),
                          "POST /api/portal/auth/logout": { status: 204 } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(h2().textContent).toBe("You are signed out");
  expect(region("oops")).toBe(why);
});

// One sign-in at a time on the page (6c review C1). While a second step is on
// its way nothing else is sent for that sign-in - "Use another account" while
// a right code is on its way showed the password form over a browser the code
// had just signed in; and an answer for a sign-in the page has left (another
// one begun meanwhile, or the person went back to the password) changes
// nothing on screen. A late SUCCESS for such a sign-in is signed out at once.
describe("one sign-in at a time on the page (6c review C1)", () => {
  const WAIT_ANSWER = "Wait a moment - the portal has not answered yet.";
  const LOGOUT = "POST /api/portal/auth/logout";
  const NOT_LEFT = "The sign-in you left was finished after all, and it could not be undone: this browser is "
    + "signed in to it. Choose \"Sign out\" if that is not what you want.";
  const send = (id, code) => {
    field(id).value = code;
    document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    return wait(200);
  };
  // the page is taken into another sign-in while an answer is on its way -
  // here by resume() (the start page's "I'm an employee" with a sign-in
  // another tab began; a link page's way back to the password does the same)
  async function anotherSignIn() {
    document.cookie = "portal_pending_csrf=proof-2; path=/";
    page.Emp.resume();
    await wait(200);
  }

  test("\"Use another account\" while a code is on its way waits for the answer - a right code then signs in", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise, [CANCEL]: { body: { status: "cancelled" } } });
    await send("cs", "123456");
    await tap("Use another account");
    expect(server.sent(CANCEL)).toEqual([]);
    expect(h2().textContent).toBe("Enter your code");
    expect(region("oops")).toBe(WAIT_ANSWER);
    held.resolve(signedIn());
    await wait(200);
    expect(h2().textContent).toBe("My training dashboard");
    expect(document.getElementById("who").textContent).toBe(EMAIL);
  });

  test("\"Use a recovery code\" while a code is on its way changes nothing - the refusal is the app code's", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise });
    await send("cs", "000000");
    await tap("Use a recovery code");
    expect(document.querySelector('label[for="cs"]').textContent).toBe("Code from your authenticator app");
    expect(region("oops")).toBe(WAIT_ANSWER);
    held.resolve(refused(401, "wrong_code", WRONG, { tries_left: 4 }));
    await wait(200);
    expect(region("oops")).toBe(`${WRONG} 4 tries left.`);
    expect(field("cs").value).toBe("");                  // an app's code: emptied for the next one
  });

  test("\"Use another account\" while the key is being fetched waits for it too", async () => {
    const held = deferred();
    await passwordStep("set_up", { [START]: () => held.promise, [CANCEL]: { body: { status: "cancelled" } } });
    await tap("Use another account");
    expect(server.sent(CANCEL)).toEqual([]);
    expect(region("oops")).toBe(WAIT_ANSWER);
    held.resolve({ body: KEY });
    await wait(200);
    expect(field("su-key").textContent).toBe("JBSW Y3DP EHPK 3PXP");
  });

  test("while the sign-in is being given up, no code is sent", async () => {
    const held = deferred();
    await passwordStep("code", { [CANCEL]: () => held.promise, [CODE]: signedIn() });
    await tap("Use another account");
    await send("cs", "123456");
    expect(server.sent(CODE)).toEqual([]);
    expect(region("oops")).toBe(WAIT_ANSWER);
    held.resolve({ body: { status: "cancelled" } });
    await wait(200);
    expect(h2().textContent).toBe("Sign in");
  });

  test("... nor a set-up code", async () => {
    const held = deferred();
    await passwordStep("set_up", { [START]: { body: KEY }, [CANCEL]: () => held.promise, [CONFIRM]: signedIn() });
    await tap("Use another account");
    await send("su", "123456");
    expect(server.sent(CONFIRM)).toEqual([]);
    expect(region("oops")).toBe(WAIT_ANSWER);
    held.resolve({ body: { status: "cancelled" } });
    await wait(200);
  });

  test("another sign-in begun while one is being given up stays on screen", async () => {
    const held = deferred();
    await passwordStep("code", { [CANCEL]: () => held.promise, [STATE]: { body: step("code") },
                                 [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 4 }) });
    await tap("Use another account");
    await anotherSignIn();
    held.resolve({ body: { status: "cancelled" } });
    await wait(200);
    expect(h2().textContent).toBe("Enter your code");
    await send("cs", "000000");                           // and it can be used
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("proof-2");
  });

  test("a sign-in that began again: an older check's answer does not bring the code step back", async () => {
    const held = deferred();
    await passwordStep("code", { [STATE]: () => held.promise, [CODE]: refused(401, "start_again", START_AGAIN) });
    page.Emp.resume();                                    // asked, the answer on its way
    await wait(0);
    await send("cs", "000000");
    expect(h2().textContent).toBe("Sign in");
    held.resolve({ body: step("code") });
    await wait(200);
    expect(h2().textContent).toBe("Sign in");
    expect(region("oops")).toBe(START_AGAIN);
  });

  test("once the answer is in, the other choices work again", async () => {
    await passwordStep("code", { [CODE]: refused(401, "wrong_code", WRONG, { tries_left: 4 }),
                                 [CANCEL]: { body: { status: "cancelled" } } });
    await send("cs", "000000");
    await tap("Use another account");
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(h2().textContent).toBe("Sign in");
  });

  test("a right code answered after the page began another sign-in: signed out at once, as that account", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise, [STATE]: { body: step("code") },
                                 [LOGOUT]: { body: { status: "signed_out" } } });
    await send("cs", "123456");
    await anotherSignIn();
    expect(h2().textContent).toBe("Enter your code");
    held.resolve(signedIn());
    await wait(200);
    const [out] = server.sent(LOGOUT);
    expect(out.headers["X-Portal-As"]).toBe("u1");      // never a newer sign-in of this browser
    expect(out.headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(h2().textContent).toBe("Enter your code");     // the sign-in on screen goes on
    expect(document.getElementById("who").textContent).toBe("");
    expect(server.sent("GET /api/portal/me")).toEqual([]);
    expect(region("say")).toBe("");
  });

  test("... and when the portal does not sign it out, it is shown signed in - and said so", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise, [STATE]: { body: step("code") },
                                 [LOGOUT]: { status: 503, body: { detail: "The server is busy - try again in a moment." } } });
    await send("cs", "123456");
    await anotherSignIn();
    held.resolve(signedIn());
    await wait(200);
    expect(h2().textContent).toBe("My training dashboard");
    expect(document.activeElement).toBe(h2());
    expect(document.getElementById("who").textContent).toBe(EMAIL);
    expect(region("oops")).toBe(NOT_LEFT);
  });

  test("... and when this browser is another account's by then, nothing more is done", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise, [STATE]: { body: step("code") },
                                 [LOGOUT]: refused(409, "other_account", "Another account ...") });
    await send("cs", "123456");
    await anotherSignIn();
    held.resolve(signedIn());
    await wait(200);
    expect(h2().textContent).toBe("Enter your code");
    expect(document.getElementById("who").textContent).toBe("");
    expect(server.sent("GET /api/portal/me")).toEqual([]);
  });

  test("a set-up finished after the page began another sign-in is signed out at once too", async () => {
    const held = deferred();
    await passwordStep("set_up", { [START]: { body: KEY }, [CONFIRM]: () => held.promise,
                                   [STATE]: { body: step("code") }, [LOGOUT]: { body: { status: "signed_out" } } });
    await send("su", "123456");
    await anotherSignIn();
    held.resolve(signedIn({ recovery_codes: CODES }));
    await wait(200);
    expect(server.sent(LOGOUT)[0].headers["X-Portal-As"]).toBe("u1");
    expect(h2().textContent).toBe("Enter your code");     // no recovery codes over it
    expect(document.getElementById("who").textContent).toBe("");
  });

  test("a refusal for a sign-in the page has left is not said over the one on screen", async () => {
    const held = deferred();
    await passwordStep("code", { [CODE]: () => held.promise, [STATE]: { body: step("code") } });
    await send("cs", "000000");
    await anotherSignIn();
    held.resolve(refused(401, "wrong_code", WRONG, { tries_left: 4 }));
    await wait(200);
    expect(region("oops")).toBe("");
    expect(field("cs").getAttribute("aria-invalid")).toBeNull();
    expect(field("cs-error").textContent).toBe("");
  });

  test("a key that comes after the page began another sign-in changes nothing (it threw a TypeError)", async () => {
    const held = deferred();
    await passwordStep("set_up", { [START]: () => held.promise, [STATE]: { body: step("code") } });
    await anotherSignIn();
    held.resolve({ body: KEY });
    await wait(200);
    expect(h2().textContent).toBe("Enter your code");
    expect(field("su-key")).toBeNull();
  });

  test("a sign-in checked again after \"Sign in with your password\" was chosen does not come back over the form", async () => {
    const held = deferred();
    server = portalServer({ [STATE]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                                      () => held.promise],
                            [CANCEL]: { body: { status: "cancelled" } }, ...employeePages() });
    page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-9" } });
    page.App.boot();
    await wait(200);
    expect(h2().textContent).toBe("Your sign-in could not be checked");
    button("Try again").click();
    await wait(200);
    await tap("Sign in with your password");
    expect(h2().textContent).toBe("Sign in");
    held.resolve({ body: step("code") });
    await wait(200);
    expect(h2().textContent).toBe("Sign in");
  });

  test("... nor does its failure", async () => {
    const held = deferred();
    server = portalServer({ [STATE]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                                      () => held.promise],
                            [CANCEL]: { body: { status: "cancelled" } }, ...employeePages() });
    page = loadPortal({ cookies: { portal_csrf: "csrf-emp", portal_pending_csrf: "proof-9" } });
    page.App.boot();
    await wait(200);
    button("Try again").click();
    await wait(200);
    await tap("Sign in with your password");
    held.resolve({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    await wait(200);
    expect(h2().textContent).toBe("Sign in");
    expect(region("oops")).toBe("");
  });
});
