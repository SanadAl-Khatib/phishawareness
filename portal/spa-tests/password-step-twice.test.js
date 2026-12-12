// Phase 8, the portal plan's item 16 (c) - the user's I1 list: "Sign in" pressed while that sign-in's password step was
// still on its way. Its own button is busy (the listener's rule), but the "Sign in" tab draws the form again with a
// fresh button: a second password step went, the first one's answer drew the code step, and the server's unfinished
// sign-in was the second's - the code was then refused ("Another sign-in was started in this browser..."). Now a
// second step of the same sign-in waits for the first: "Wait a moment - the portal has not answered yet." A sign-in
// the page has left ("Forgot password?", the start page) is not this one: a new one may go (R2-F1's design).
import { deferred, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait } from
  "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const EMAIL = "ann@example.test";
const WAIT = "Wait a moment - the portal has not answered yet.";
let server, page;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent.trim();
const button = (text) => [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === text);
const begins = (proof) => () => {
  document.cookie = `portal_pending_csrf=${proof}; path=/`;
  return { body: { next: "code", email: EMAIL, expires_at: new Date(T0 + 5 * 60_000).toISOString() } };
};
function signIn() {
  $("le").value = EMAIL;
  $("lp").value = "correct horse battery staple";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
}
async function signInForm(routes) {
  server = portalServer({ [EMP_SESSION]: signedOut(), ...employeePages(), ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

test("the Sign in tab, then Sign in again while the first step is on its way: refused, said - one step goes", async () => {
  const held = deferred();
  await signInForm({ [LOGIN]: () => held.promise });
  signIn();
  await wait(0);
  button("Sign in").click();                                            // the tab: the form drawn again
  await wait(200);
  expect(h1()).toBe("Sign in");
  signIn();                                                             // its fresh button
  await wait(200);
  expect(server.sent(LOGIN)).toHaveLength(1);
  expect(region("oops")).toBe(WAIT);
  held.resolve(begins("proof-1")());
  await wait(200);
  expect(h1()).toBe("Enter your code");                                 // the first step's code step, its own proof
});

test("once that step has answered, the form takes a new one", async () => {
  await signInForm({ [LOGIN]: [{ status: 401, body: { detail: "Incorrect email or password." } }, begins("proof-2")] });
  signIn();
  await wait(200);
  expect(region("oops")).toBe("Incorrect email or password.");
  signIn();
  await wait(200);
  expect(server.sent(LOGIN)).toHaveLength(2);
  expect(h1()).toBe("Enter your code");
});

test("a sign-in the page left is not this one: after Forgot password? and back, a new step goes at once", async () => {
  const held = deferred();
  await signInForm({ [LOGIN]: [() => held.promise, begins("proof-2")] });
  signIn();
  await wait(0);
  button("Forgot password?").click();
  await wait(200);
  button("Back to sign in").click();
  await wait(200);
  signIn();
  await wait(200);
  expect(server.sent(LOGIN)).toHaveLength(2);
  expect(region("oops")).toBe("");
  expect(h1()).toBe("Enter your code");
  held.resolve({ status: 401, body: { detail: "Incorrect email or password." } });    // the left one's: not said
  await wait(200);
  expect([h1(), region("oops")]).toEqual(["Enter your code", ""]);
});
