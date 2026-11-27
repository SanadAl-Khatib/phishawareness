// The reviewer's R1-F1 (point 1, point 1b): a sign-in the page left while its password step was on its way - the
// start page, "Forgot password?", "Create account", a link page - was only "not taken": the server's unfinished sign-in
// (the password proven, its cookie pair set by the late answer) stayed, and the next "I'm an employee" or a reload took
// it up again at "Enter your code - Signing in as ...", for whoever sat there. Now the late yes gives that sign-in up at
// the server at once, quietly, as "Use another account" does (POST /api/portal/auth/login/cancel with that sign-in's
// proof): nothing is drawn, and the next "I'm an employee" or a reload shows the sign-in form.
import { deferred, employeePages, loadPortal, portalServer, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const CANCEL = "POST /api/portal/auth/login/cancel";
const INSPECT = "POST /api/portal/account/link/inspect";
const EMAIL = "ann@example.test";
const STEP = { next: "code", email: EMAIL, expires_at: "2026-11-28T09:05:00+00:00" };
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
const h2 = () => $("view").querySelector("h2").textContent;
const button = (label) => [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === label);
const pending = () => document.cookie.split("; ").some((c) => c.startsWith("portal_pending_csrf="));
// the server's own cookies: the late yes sets the unfinished sign-in's pair, the cancel clears it
const begins = () => { document.cookie = "portal_pending_csrf=proof-1; path=/"; return { body: STEP }; };
const cancelled = () => {
  document.cookie = "portal_pending_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
  return { body: { status: "cancelled" } };
};
async function passwordStepHeld(cancel = cancelled) {
  const held = deferred();
  server = portalServer({ [EMP_SESSION]: signedOut(), ...employeePages(), [LOGIN]: () => held.promise,
                          [STATE]: { body: STEP }, [CANCEL]: cancel,
                          [INSPECT]: { body: { purpose: "reset", email: "bob@example.test" } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
  return held;
}
const WAYS = [
  ["the start page", () => { button("Back to the start page").click(); }, START],
  ["\"Forgot password?\"", () => { button("Forgot password?").click(); }, "Forgot your password?"],
  ["\"Create account\"", () => { button("Create account").click(); }, "Create your account"],
  ["a link page", () => { window.location.hash = "#link=tok-123"; }, "Choose a new password"],
];

describe("a left password step's late yes gives the unfinished sign-in up at the server", () => {
  test.each(WAYS)("left by %s: the cancel sent at once, with that sign-in's proof - nothing drawn", async (_, leave,
    title) => {
    const held = await passwordStepHeld();
    leave();
    await wait(200);
    expect(h2()).toBe(title);
    held.resolve(begins());
    await wait(400);
    expect(h2()).toBe(title);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("proof-1");
    expect(server.sent(CANCEL)[0].headers["X-Portal-As"]).toBeUndefined();
    expect(pending()).toBe(false);
  });

  test("the next \"I'm an employee\": the sign-in form - the left sign-in is not taken up again", async () => {
    const held = await passwordStepHeld();
    button("Back to the start page").click();
    await wait(200);
    held.resolve(begins());
    await wait(400);
    page.App.enter("employee");
    await wait(400);
    expect(server.sent(STATE)).toHaveLength(0);
    expect(h2()).toBe("Sign in");
  });

  test("a reload: the start page - the left sign-in is not taken up again", async () => {
    const held = await passwordStepHeld();
    button("Back to the start page").click();
    await wait(200);
    held.resolve(begins());
    await wait(400);
    // a reload keeps the browser's cookies as they are now
    const kept = Object.fromEntries(document.cookie.split("; ").filter(Boolean).map((c) => c.split("=")));
    page = loadPortal({ cookies: kept });
    page.App.boot();
    await wait(400);
    expect(server.sent(STATE)).toHaveLength(0);
    expect(h2()).toBe(START);
  });

  test("a cancel that is refused changes nothing on the page (the sign-in ends by itself)", async () => {
    const held = await passwordStepHeld({ status: 503, body: { detail: "The server is busy - try again in a moment." } });
    button("Back to the start page").click();
    await wait(200);
    held.resolve(begins());
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(h2()).toBe(START);
    expect($("say").textContent + $("oops").textContent).toBe("");
  });
});

describe("as before", () => {
  test("the late refusal of a left password step: nothing to give up - no cancel", async () => {
    const held = await passwordStepHeld();
    button("Back to the start page").click();
    await wait(200);
    held.resolve({ status: 401, body: { detail: "Incorrect email or password." } });
    await wait(400);
    expect(server.sent(CANCEL)).toHaveLength(0);
  });
  test("a yes with nothing left: the code step - no cancel", async () => {
    const held = await passwordStepHeld();
    held.resolve(begins());
    await wait(400);
    expect(h2()).toBe("Enter your code");
    expect(server.sent(CANCEL)).toHaveLength(0);
  });
});
