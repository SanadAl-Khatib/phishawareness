// Phase 8, the portal plan's item 16 (a) - the user's I1 list: "Email me a link" (Create account, Forgot password?)
// answered after the person changed screens was said on whatever screen was shown then - its yes in that screen's
// status line, a refusal in its alert line, as if they were that screen's. Now the answer is said where it belongs:
// on its own screen as before; on a screen left (another tab of the card, Back to sign in, the start page) a yes is
// a toast - the server's own sentence - and a refusal is said in the alert line, named: "Link not sent: <its
// sentence>" (F1 point 10b's pattern, N648). No answer at all is said in the page's own words, never the browser's.
import { NETWORK, deferred, loadPortal, portalServer, region, signedOut, unloadPortal, wait, withF8 } from "./harness.js";

const REGISTER = "POST /api/portal/auth/register";
const FORGOT = "POST /api/portal/auth/forgot";
const SIGNUP_ANSWER = "If this address belongs to someone on your organisation's staff list, an email with a link to "
  + "set up your account is on its way - check your inbox.";
const FORGOT_ANSWER = "If an account uses this address, an email with a link to choose a new password is on its way - "
  + "check your inbox. The link works for 1 hour.";
const ROSTER_DOWN = { status: 503, body: { detail: "The staff list cannot be checked right now - try again in a few minutes." } };
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1").textContent.trim();
const toast = () => $("toast").textContent;
const button = (text) => [...$("view").querySelectorAll("button")].find((b) => b.textContent.trim() === text);
// the employee's card on `tab`, an address typed, "Email me a link" pressed - its answer `answer`
async function pressed(tab, path, answer) {
  server = portalServer({ "GET /api/portal/auth/session": signedOut(), [path]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  page.Emp.authScreen(tab);
  $(tab === "register" ? "re" : "fe").value = "ann@example.test";
  $("view").querySelector("form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  await wait(0);
}

describe("on its own screen, as before", () => {
  test("Create account's yes in the status line", async () => {
    await pressed("register", REGISTER, { status: 202, body: { message: SIGNUP_ANSWER } });
    await wait(200);
    expect([h1(), region("say"), region("oops"), toast()]).toEqual(["Create your account", SIGNUP_ANSWER, "", ""]);
  });

  test("Forgot password's refusal in the alert line, its own sentence", async () => {
    await pressed("forgot", FORGOT, ROSTER_DOWN);
    await wait(200);
    expect([h1(), region("say"), region("oops")])
      .toEqual(["Forgot your password?", "", "The staff list cannot be checked right now - try again in a few minutes."]);
  });

  test("no answer at all: the page's own words, never the browser's", async () => {
    await pressed("register", REGISTER, NETWORK);
    await wait(200);
    expect(region("oops")).toBe("The portal did not answer - try again.");
  });
});

describe("on a screen left before the answer came", () => {
  test("Create account, then the Sign in tab: the yes is a toast - the sign-in card's lines stay as they are", async () => {
    const held = deferred();
    await pressed("register", REGISTER, () => held.promise);
    button("Sign in").click();
    await wait(200);
    expect(h1()).toBe("Sign in");
    held.resolve({ status: 202, body: { message: SIGNUP_ANSWER } });
    await wait(200);
    // the tab's first toast: heard with how to reach its Dismiss (A56-2, N1959)
    expect([region("say"), region("oops"), toast()]).toEqual(["", "", withF8(SIGNUP_ANSWER)]);
    await wait(10_000);
    expect(toast()).toBe(withF8(SIGNUP_ANSWER));   // it was 8 s; since N1512 a toast stays until it is dismissed
  });

  test("Forgot password, then Back to sign in: the yes is a toast", async () => {
    const held = deferred();
    await pressed("forgot", FORGOT, () => held.promise);
    button("Back to sign in").click();
    await wait(200);
    held.resolve({ status: 202, body: { message: FORGOT_ANSWER } });
    await wait(200);
    expect([h1(), region("say"), region("oops"), toast()]).toEqual(["Sign in", "", "", withF8(FORGOT_ANSWER)]);
  });

  test("Create account, then the start page: a refusal is named in the alert line", async () => {
    const held = deferred();
    await pressed("register", REGISTER, () => held.promise);
    button("Back to the start page").click();
    await wait(200);
    held.resolve(ROSTER_DOWN);
    await wait(200);
    expect([h1(), region("say"), region("oops")]).toEqual(["How would you like to continue?", "",
      "Link not sent: The staff list cannot be checked right now - try again in a few minutes."]);
  });

  test("Forgot password, then Back to sign in: no answer at all is named too", async () => {
    const held = deferred();
    await pressed("forgot", FORGOT, () => held.promise);
    button("Back to sign in").click();
    await wait(200);
    held.resolve(NETWORK);
    await wait(200);
    expect(region("oops")).toBe("Link not sent: The portal did not answer - try again.");
  });
});
