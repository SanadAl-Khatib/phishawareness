// An employee's own two-step sign-in (Phase 6c step 7; 6c Gate 1 Q1): a page
// of the dashboard says how many recovery codes are left; ten new ones (the
// earlier ones stop working) and moving to another authenticator app (a new
// phone, or a lost one) are each behind a code - a session alone, left open
// or stolen, changes nothing. One change at a time; while one is on its way,
// and while new recovery codes are on screen, the other pages wait (the
// user's decision of 2026-10-11: the codes are shown this once).
import {
  authenticator, deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const STATE = "GET /api/portal/two-step";
const RENEW = "POST /api/portal/two-step/recovery-codes";
const START = "POST /api/portal/two-step/replace/start";
const CONFIRM = "POST /api/portal/two-step/replace/confirm";
const CANCEL = "POST /api/portal/two-step/replace/cancel";
const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
               "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["11", "01"],
              until: "2026-10-10T09:30:00+00:00" };
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const RENEWED = "Your new recovery codes are in use - the earlier ones no longer work.";
const REPLACED = "Your new authenticator app is in use - the old one and the earlier recovery codes no longer "
  + "work. Your other sign-ins were ended.";
const SAVE_FIRST = "Save your new recovery codes first - they are shown only this once. Then choose "
  + "\"I have saved them\".";
const WAIT = "Your two-step sign-in is being changed - wait for the answer.";
const KEY_GONE = "The key you scanned is no longer waiting - its half hour is up, or this change was given up "
  + "or begun again somewhere else. Delete the entry you just added in the app, then start again here.";
const KEY_TRIED_OUT = "That code is not right, and that was the last try for this key: it is no longer "
  + "waiting. Delete the entry you just added in the app, then start again here.";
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

const refused = (status, code, detail, more = {}) => ({ status, body: { detail, code, ...more } });
const left = (n) => ({ body: { recovery_codes_left: n } });
const h1 = () => document.querySelector("#view h1");          // the page's own heading
const h2 = () => document.querySelector("#empbody h2");          // a form's, or the new codes'
const button = (text) => [...document.querySelectorAll("#view button, #sideNav button")].find((b) => b.textContent.trim() === text);
const tap = async (text) => {
  const b = button(text);
  if (!b) throw new Error(`no button "${text}"`);
  b.focus();                                       // as a real click does
  b.click();
  await wait(200);
};
const field = () => document.querySelector("#empbody form input");
const fieldError = () => document.getElementById(`${field().id}-error`);
function submit(code) {
  field().value = code;
  field().focus();
  document.querySelector("#empbody form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}

// Signed in, on the dashboard; then its "Two-step sign-in" page.
async function section(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [STATE]: left(10), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await tap("Two-step sign-in");
}

describe("the page", () => {
  test("the dashboard's pages are buttons - the one shown is marked", async () => {
    await section();
    const tabs = [...document.querySelectorAll("#sideNav button")];
    expect(tabs.map((b) => b.textContent.trim()))
      .toEqual(["My training", "Policies", "History", "Two-step sign-in", "Security"]);       // Security: Phase 7a
    expect(tabs.map((b) => b.getAttribute("aria-current"))).toEqual([null, null, null, "page", null]);
    expect(tabs.every((b) => b.type === "button")).toBe(true);
    // the button pressed went with the old page: the focus is on the new page's h1 (N706)
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });

  test("says what two-step sign-in is and how many recovery codes are left", async () => {
    await section();
    expect(h1().textContent).toBe("Two-step sign-in");
    expect(document.getElementById("ts-left").textContent).toBe("You have 10 recovery codes left.");
    expect(button("Make new recovery codes")).toBeTruthy();
    expect(button("Change authenticator app")).toBeTruthy();
    expect(document.title).toBe("Two-step sign-in - Awareness & Remediation Portal");
  });

  test("from two codes down it advises making new ones", async () => {
    await section({ [STATE]: left(1) });
    expect(document.getElementById("ts-left").textContent).toBe("You have 1 recovery code left. Make new ones "
      + "under \"Two-step sign-in\" - without one, a lost phone locks you out until an administrator resets your "
      + "two-step sign-in.");
  });

  test("a count that could not be read: said, and \"Try again\" reads it", async () => {
    await section({ [STATE]: [{ status: 503, body: { detail: "The server is busy - try again in a moment." } },
                              left(4)] });
    expect(document.getElementById("ts-left").textContent)
      .toBe("Could not check your recovery codes: The server is busy - try again in a moment.");
    expect(region("oops")).toBe("Could not check your recovery codes: The server is busy - try again in a moment.");   // nothing was said before it (A7)
    await tap("Try again");
    expect(document.getElementById("ts-left").textContent).toBe("You have 4 recovery codes left.");
    expect(document.activeElement).toBe(h1());          // the button went: the focus to the heading
  });
});

describe("new recovery codes", () => {
  test("asks for the app's code - one change at a time, the focus in the field", async () => {
    await section();
    await tap("Make new recovery codes");
    const form = document.querySelector("#empbody form");
    expect(form.querySelector("h2").textContent).toBe("Make new recovery codes");
    expect(document.getElementById("ts-renew-intro").textContent)
      .toBe("New codes replace the ones you have now - those stop working.");
    expect(document.querySelector('label[for="ts-renew"]').textContent).toBe("Code from your authenticator app");
    expect(field().getAttribute("aria-describedby")).toBe("ts-renew-intro ts-renew-error");
    expect(field().getAttribute("autocomplete")).toBe("one-time-code");
    expect(document.activeElement).toBe(field());
    expect(button("Change authenticator app")).toBeUndefined();     // one change at a time
  });

  test("a right code: the new codes, held until saved - then said, and the count read again", async () => {
    await section({ [RENEW]: { body: { recovery_codes: CODES } }, [STATE]: [left(3), left(10)] });
    await tap("Make new recovery codes");
    await submit("123456");
    const [sent] = server.sent(RENEW);
    expect(sent.json()).toEqual({ code: "123456" });
    expect(sent.headers["X-CSRF-Token"]).toBe("csrf-emp");           // the session's own
    expect(sent.headers["X-Portal-As"]).toBe("u1");
    expect(h2().textContent).toBe("Save your new recovery codes");
    expect(document.activeElement).toBe(h2());
    expect([...document.querySelectorAll("#empbody ul.codes li")].map((li) => li.textContent)).toEqual(CODES);
    expect(region("say")).toBe("");                                   // "Checking your code..." is over (A4)
    // the other pages wait
    await tap("My training");
    expect(region("oops")).toBe(SAVE_FIRST);
    expect(h2().textContent).toBe("Save your new recovery codes");
    await tap("I have saved them");
    expect(region("say")).toBe(RENEWED);
    expect(document.getElementById("ts-left").textContent).toBe("You have 10 recovery codes left.");
    expect(document.activeElement).toBe(h1());
    await tap("My training");
    expect(document.querySelector("#view h1").textContent).toBe("My training");
  });

  test("a count that cannot be read after saving: what changed is still said, the failure in the count (review A7)", async () => {
    await section({ [RENEW]: { body: { recovery_codes: CODES } }, [STATE]: [left(3), { status: 503, body: { detail: "The server is busy - try again in a moment." } }] });
    await tap("Make new recovery codes");
    await submit("123456");
    await tap("I have saved them");
    expect(region("say")).toBe(RENEWED);
    expect(region("oops")).toBe("");
    expect(document.getElementById("ts-left").textContent).toBe("Could not check your recovery codes: The server is busy - try again in a moment.");
  });

  test("the new codes can be copied", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await section({ [RENEW]: { body: { recovery_codes: CODES } } });
    await tap("Make new recovery codes");
    await submit("123456");
    await tap("Copy");
    expect(writeText).toHaveBeenCalledWith(CODES.join("\n"));
  });

  test("a wrong code: said at the field, which is emptied - never a sign-out", async () => {
    await section({ [RENEW]: refused(403, "wrong_code", WRONG) });
    await tap("Make new recovery codes");
    await submit("000000");
    expect(fieldError().textContent).toBe(WRONG);
    expect(field().getAttribute("aria-invalid")).toBe("true");
    expect(field().value).toBe("");
    expect(region("oops")).toBe(WRONG);
    expect(document.activeElement).toBe(field());
    expect(document.querySelector("#view h1").textContent).toBe("Two-step sign-in");
  });

  test("a locked account: from when codes are checked again", async () => {
    await section({ [RENEW]: refused(429, "locked", LOCKED, { until: "2026-10-10T10:00:00+00:00" }) });
    await tap("Make new recovery codes");
    await submit("000000");
    expect(region("oops")).toBe(`${LOCKED} Try again after 10:00.`);
    expect(fieldError().textContent).toBe("");                      // not about what was typed (A3)
    expect(field().getAttribute("aria-invalid")).toBeNull();
    expect(document.activeElement).toBe(field());
  });

  test("while the answer is on its way the other pages wait", async () => {
    const held = deferred();
    await section({ [RENEW]: () => held.promise });
    await tap("Make new recovery codes");
    await submit("123456");
    await tap("Policies");
    expect(region("oops")).toBe(WAIT);
    expect(server.sent("GET /api/portal/policies")).toHaveLength(1);        // only the dashboard's own load
    held.resolve({ body: { recovery_codes: CODES } });
    await wait(200);
    expect(h2().textContent).toBe("Save your new recovery codes");
  });

  test("an older answer about the count never overwrites a newer one", async () => {
    const first = deferred();
    await section({ [STATE]: [() => first.promise, left(10)], [RENEW]: { body: { recovery_codes: CODES } } });
    await tap("Make new recovery codes");
    await submit("123456");
    expect(document.getElementById("ts-count").classList.contains("hidden")).toBe(true);   // the codes instead
    await tap("I have saved them");
    expect(document.getElementById("ts-left").textContent).toBe("You have 10 recovery codes left.");
    first.resolve(left(3));                               // the page's first question, answered late
    await wait(200);
    expect(document.getElementById("ts-left").textContent).toBe("You have 10 recovery codes left.");
  });

  test("Cancel is not heard while the code is being checked", async () => {
    const held = deferred();
    await section({ [RENEW]: () => held.promise });
    await tap("Make new recovery codes");
    await submit("123456");
    expect(region("say")).toBe("Checking your code...");             // A4
    await tap("Cancel");
    expect(document.querySelector("#empbody form")).not.toBeNull();
    expect(region("oops")).toBe(WAIT);                                // said, not silently ignored (A4)
    held.resolve(refused(403, "wrong_code", WRONG));
    await wait(200);
    expect(region("oops")).toBe(WRONG);
  });

  test("a form left open is gone when the page is opened again", async () => {
    await section();
    await tap("Make new recovery codes");
    await tap("My training");
    await tap("Two-step sign-in");
    expect(document.querySelector("#empbody form")).toBeNull();
    expect(button("Make new recovery codes")).toBeTruthy();
  });

  test("Cancel closes the form - the focus back on the button that opened it", async () => {
    await section();
    await tap("Make new recovery codes");
    await tap("Cancel");
    expect(document.querySelector("#empbody form")).toBeNull();
    expect(document.activeElement).toBe(button("Make new recovery codes"));
  });

  test("a session that ended meanwhile: the signed-out screen - and nothing said over it", async () => {
    const where = { at: "2026-10-10T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" };
    await section({ [RENEW]: signedOut("signed_in_elsewhere",
                                       "You were signed out because this account signed in somewhere else.", where),
                    "POST /api/portal/auth/logout": { status: 204 } });
    await tap("Make new recovery codes");
    await submit("123456");
    expect(document.querySelector("#view h1").textContent).toBe("You are signed out");
    expect(region("oops")).toContain("That sign-in was at");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });
});

describe("changing the authenticator app", () => {
  test("first a code that shows who asks - the current app's or a recovery code", async () => {
    await section();
    await tap("Change authenticator app");
    expect(document.querySelector("#empbody form h2").textContent).toBe("Change authenticator app");
    expect(document.querySelector('label[for="ts-replace"]').textContent)
      .toBe("Code from your current authenticator app, or a recovery code");
    expect(document.getElementById("ts-replace-hint").textContent)
      .toBe("Without the old phone, type one of your recovery codes - it is used up.");
    expect(field().getAttribute("aria-describedby")).toBe("ts-replace-intro ts-replace-hint ts-replace-error");
    // a password manager that keeps the app's codes may fill it (6c review A9)
    expect(field().getAttribute("autocomplete")).toBe("one-time-code");
    expect(field().getAttribute("autocapitalize")).toBe("characters");
    expect(field().hasAttribute("inputmode")).toBe(false);
  });

  test("then the new app's key - the form opens on its heading, the deadline with the field", async () => {
    await section({ [START]: { body: KEY }, [STATE]: [left(10), left(9)] });
    await tap("Change authenticator app");
    await submit("AAAA-BBBB-CC");
    expect(server.sent(START)[0].json()).toEqual({ code: "AAAA-BBBB-CC" });
    const form = document.querySelector("#empbody form");
    expect(form.querySelector("h2").textContent).toBe("Add the new app");
    expect(document.activeElement).toBe(form.querySelector("h2"));
    expect(form.querySelector("svg.qr")).not.toBeNull();
    expect(document.getElementById("ts-key").textContent).toBe("JBSW Y3DP EHPK 3PXP");
    expect(document.getElementById("ts-confirm-hint").textContent)
      .toBe("Finish by 09:30 - after that, the key no longer works and you start again.");
    // a recovery code may have begun it: one fewer
    expect(document.getElementById("ts-left").textContent).toBe("You have 9 recovery codes left.");
  });

  test("the new key can be copied without its spaces", async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    await section({ [START]: { body: KEY } });
    await tap("Change authenticator app");
    await submit("123456");
    await tap("Copy key");
    expect(writeText).toHaveBeenCalledWith("JBSWY3DPEHPK3PXP");
  });

  test("a wrong recovery code is said in its own words and stays; a wrong app code is emptied", async () => {
    await section({ [START]: refused(403, "wrong_code", WRONG) });
    await tap("Change authenticator app");
    await submit("AAAA-BBBB-CX");
    expect(region("oops")).toBe("That recovery code is not right - check it and type it again.");
    expect(field().value).toBe("AAAA-BBBB-CX");
    await submit("000000");
    expect(region("oops")).toBe(WRONG);
    expect(field().value).toBe("");
  });

  test("a code the new app made: the new recovery codes, held - then said what changed", async () => {
    await section({ [START]: { body: KEY }, [CONFIRM]: { body: { recovery_codes: CODES } } });
    await tap("Change authenticator app");
    await submit("123456");
    await submit("654321");
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "654321" });
    expect(h2().textContent).toBe("Save your new recovery codes");
    await tap("History");
    expect(region("oops")).toBe(SAVE_FIRST);
    await tap("I have saved them");
    expect(region("say")).toBe(REPLACED);
  });

  test("a wrong code from the new app: the tries this key has left", async () => {
    await section({ [START]: { body: KEY }, [CONFIRM]: refused(403, "wrong_code", WRONG, { tries_left: 3 }) });
    await tap("Change authenticator app");
    await submit("123456");
    await submit("000000");
    expect(region("oops")).toBe(`${WRONG} 3 tries left.`);
    expect(field().value).toBe("");
    expect(document.querySelector("#empbody form h2").textContent).toBe("Add the new app");
  });

  test("its last try: the first step again, saying why", async () => {
    await section({ [START]: { body: KEY },
                    [CONFIRM]: refused(403, "wrong_code", "That code is not right ... start again.", { tries_left: 0 }) });
    await tap("Change authenticator app");
    await submit("123456");
    await submit("000000");
    expect(document.querySelector("#empbody form h2").textContent).toBe("Change authenticator app");
    expect(region("oops")).toBe(KEY_TRIED_OUT);
    // the first step again, its field empty and new: nothing wrong in it yet -
    // the focus on the form's heading, the field next (A3)
    expect(fieldError().textContent).toBe("");
    expect(field().getAttribute("aria-invalid")).toBeNull();
    expect(document.activeElement).toBe(h2());
  });

  test("a key no longer waiting and a count that cannot be read: why is still said (review A7)", async () => {
    await section({ [START]: { body: KEY }, [CONFIRM]: refused(409, "no_secret", "There is nothing to confirm yet ..."),
                    [STATE]: [left(3), left(3), { status: 503, body: { detail: "The server is busy - try again in a moment." } }] });
    await tap("Change authenticator app");
    await submit("123456");
    await submit("654321");
    expect(region("oops")).toBe(KEY_GONE);
    expect(document.getElementById("ts-left").textContent).toBe("Could not check your recovery codes: The server is busy - try again in a moment.");
  });

  test("a key no longer waiting: the first step again, saying why", async () => {
    await section({ [START]: { body: KEY }, [CONFIRM]: refused(409, "no_secret", "There is nothing to confirm yet ...") });
    await tap("Change authenticator app");
    await submit("123456");
    await submit("654321");
    expect(document.querySelector("#empbody form h2").textContent).toBe("Change authenticator app");
    expect(region("oops")).toBe(KEY_GONE);
    expect(field().getAttribute("aria-invalid")).toBeNull();        // the new field: nothing wrong in it (A3)
    expect(document.activeElement).toBe(h2());
    // what began it elsewhere may have spent a recovery code: the count is read again
    expect(server.sent(STATE)).toHaveLength(3);
  });

  // 6c review C2: leaving it by another page sent nothing - the key waited half
  // an hour, and getting back to it took another code (for a lost phone, another
  // recovery code). The page holds it: finished, or given up with Cancel.
  test("the new app's key holds the page: another page waits until it is finished or given up", async () => {
    await section({ [START]: { body: KEY }, [CANCEL]: { body: { status: "cancelled" } } });
    await tap("Change authenticator app");
    await submit("AAAA-BBBB-CC");
    await tap("My training");
    expect(region("oops")).toBe("Finish adding the new app, or choose \"Cancel\" to give it up - the key on screen "
      + "is shown only here, and starting again takes another code.");
    expect(h2().textContent).toBe("Add the new app");
    expect(document.getElementById("ts-key").textContent).toBe("JBSW Y3DP EHPK 3PXP");
    expect(server.sent(CANCEL)).toEqual([]);
    await tap("Cancel");
    await tap("My training");
    expect(document.querySelector("#view h1").textContent).toBe("My training");
    expect(document.querySelector("#empbody form")).toBeNull();
  });

  test("Cancel gives the new key up at once - the focus back on the button that began it", async () => {
    await section({ [START]: { body: KEY }, [CANCEL]: { body: { status: "cancelled" } } });
    await tap("Change authenticator app");
    await submit("123456");
    await tap("Cancel");
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(document.querySelector("#empbody form")).toBeNull();
    expect(document.activeElement).toBe(button("Change authenticator app"));
  });
});

// A step-up paused for this network's code (Phase 7a, N125): the code that
// answered the pause used the time step of the one typed here - the portal
// takes each step once, never an earlier one after a later (mfa.py
// _use_step) - so the change is not sent again and no wrong code is counted;
// the page says why in its alert line (nothing in the field was wrong), the
// field empty and focused for the next code. (authenticator(): a code IS its
// time step.)
describe("a change paused for this network's code (N125)", () => {
  const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used "
    + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } };
  const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
    + "shows.";
  test("is not sent again: no wrong code counted; said, the field empty and focused - the form stays", async () => {
    const app = authenticator();
    await section({
      [RENEW]: [PAUSED, (r) => (app.take(r.json().code) ? { body: { recovery_codes: CODES } }
                                                         : refused(403, "wrong_code", WRONG))],
      "POST /api/portal/auth/session/confirm": (r) => (app.take(r.json().code) ? { body: { status: "ok" } }
                                                                                : refused(403, "wrong_code", WRONG)),
    });
    await tap("Make new recovery codes");
    await submit("100");
    const dlg = document.getElementById("confirm-dlg");
    expect(dlg.open).toBe(true);
    const cc = document.getElementById("cc");
    // the code still on screen (step 100 - authenticator()): right for the network; six digits, as the
    // question sends only a complete code (A1)
    cc.value = "000100";
    cc.focus();
    cc.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(400);
    expect(dlg.open).toBe(false);
    expect(server.sent(RENEW)).toHaveLength(1);
    expect(app.misses).toBe(0);
    expect(region("oops")).toBe(CODE_FIRST);
    expect(field().id).toBe("ts-renew");             // the form stays
    expect(field().value).toBe("");
    expect(field().hasAttribute("aria-invalid")).toBe(false);
    expect(document.activeElement).toBe(field());
  });
});
