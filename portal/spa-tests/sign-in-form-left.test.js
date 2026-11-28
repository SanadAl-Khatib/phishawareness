// F1 point 1b (Phase 7b's Gate 2; the manager's call after point 1 - FX131's rule, N641): on the employee's sign-in
// form, "Forgot password?" and "Create account" pressed while the password step was still on its way left that
// sign-in running in the page: its late yes drew the code step over the screen the person went to ("Forgot your
// password?", "Create your account" - or the sign-in form again after "Back to sign in"), and its late refusal was
// said there. Now leaving the sign-in form drops that sign-in's run, as the start page does (point 1): the password
// step's late yes is not taken (it signs nobody in), a late refusal is not said - nothing of it is drawn over the page
// the person went to. Pressing "Sign in" on the sign-in form itself leaves nothing: the late yes goes on (as before).
import { deferred, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const STATE = "GET /api/portal/auth/login/state";
const CANCEL = "POST /api/portal/auth/login/cancel";
const EMAIL = "ann@example.test";
const FORGOT = "Forgot your password?";
const REGISTER = "Create your account";
const SIGN_IN = "Sign in";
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
async function press(label) {
  const b = button(label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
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
// the password step's yes sets the unfinished sign-in's cookies (its CSRF one readable) - as the server does
const begins = () => {
  document.cookie = "portal_pending_csrf=proof-1; path=/";
  return { body: { next: "code", email: EMAIL, expires_at: "2026-11-28T09:05:00+00:00" } };
};
const REFUSED = { status: 401, body: { detail: "Incorrect email or password." } };
// the employee's sign-in form, its password step sent and held
async function passwordStepHeld() {
  const held = deferred();
  // (review R1-F1: a late yes of a left step gives its unfinished sign-in up - left-sign-in-given-up.test.js)
  server = portalServer({ [EMP_SESSION]: [signedOut(), session()], [LOGIN]: () => held.promise,
                          [CANCEL]: { body: { status: "cancelled" } } });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(h2()).toBe(SIGN_IN);
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(200);
  expect(server.sent(LOGIN)).toHaveLength(1);
  return held;
}
// The screen the person went to stays once the late answer is in: its heading, the focus where it was, no code
// step, nothing asked about the sign-in, nothing said.
async function stays(held, answer, title) {
  expect(h2()).toBe(title);
  const focus = document.activeElement, said = heard();
  held.resolve(typeof answer === "function" ? answer() : answer);
  await wait(400);
  expect(h2()).toBe(title);
  expect($("cs")).toBeNull();                                         // no code step
  expect(document.activeElement).toBe(focus);
  expect(server.sent(STATE)).toHaveLength(0);
  expect(said()).toEqual([]);
}

describe("the password step on its way, then a way off the sign-in form", () => {
  const WAYS = [
    ["\"Forgot password?\"", "Forgot password?", FORGOT],
    ["\"Create account\"", "Create account", REGISTER],
  ];
  test.each(WAYS)("%s: its late yes is not taken - no code step there", async (_, label, title) => {
    const held = await passwordStepHeld();
    await press(label);
    await stays(held, begins, title);
    expect(server.sent(CANCEL)).toHaveLength(1);                      // given up at the server (R1-F1)
  });

  test.each(WAYS)("%s: its late refusal is not said there", async (_, label, title) => {
    const held = await passwordStepHeld();
    await press(label);
    await stays(held, REFUSED, title);
  });

  test("\"Forgot password?\", then \"Back to sign in\": the late yes is not taken on the sign-in form either",
    async () => {
      const held = await passwordStepHeld();
      await press("Forgot password?");
      await press("Back to sign in");
      await stays(held, begins, SIGN_IN);
      expect(server.sent(CANCEL)).toHaveLength(1);                    // given up at the server (R1-F1)
      expect($("le").value).toBe(EMAIL);                              // the address kept, as before
    });

  test("\"Create account\", then \"Sign in\": the late refusal is not said on the sign-in form", async () => {
    const held = await passwordStepHeld();
    await press("Create account");
    await press("Sign in");
    await stays(held, REFUSED, SIGN_IN);
  });
});

describe("the sign-in form itself is not left (as before)", () => {
  test("\"Sign in\" pressed on it while the step is on its way: the late yes goes on - the code step", async () => {
    const held = await passwordStepHeld();
    await press("Sign in");
    expect(h2()).toBe(SIGN_IN);
    held.resolve(begins());
    await wait(400);
    expect(h2()).toBe("Enter your code");
    expect($("cs")).not.toBeNull();
  });

  test("the late yes with nothing pressed: the code step (as before)", async () => {
    const held = await passwordStepHeld();
    held.resolve(begins());
    await wait(400);
    expect(h2()).toBe("Enter your code");
  });
});
