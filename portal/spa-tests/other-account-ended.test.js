// The final security review's po-auth-4, the page's half. One browser, two people: Ann's tab is open, Bob signed in in
// another tab and then again at home, which ended his session here. Ann's tab was told Bob's end - when, from which
// browser and network he signed in again - and its sign-out took the cookies his own tab needs to hear the same.
// The server refuses Ann's tab with 409 `other_account` once it compares the account with an ENDED session's too (the
// server's half). The page then offered "Continue as that account", asked as nobody in particular, and drew Bob's end
// after all. Now that way leads to the sign-in form, says that the other sign-in has ended and nothing more, and
// leaves its cookies; and the quiet sign-out of an end screen names the account the tab showed, so that the server can
// tell whose session it is asked to forget.
import {
  MIN, buttonsIn, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const OTHER = { status: 409, body: { detail: "This browser is now signed in to another account.", code: "other_account" } };
const WHERE = { at: "2026-12-22T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" };
const BOBS_END = signedOut("signed_in_elsewhere",
  "You were signed out because this account signed in somewhere else.", WHERE);
const ENDED_THERE = "That account's sign-in in this browser has ended. Sign in to go on.";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const KINDS = [
  ["employee", { asks: "GET /api/portal/auth/session", out: "POST /api/portal/auth/logout", id: "u1",
    pages: employeePages(), signedIn: () => session(), form: "Sign in" }],
  ["admin", { asks: "GET /api/portal/admin/auth/session", out: "POST /api/portal/admin/auth/logout", id: "pa-1",
    pages: { "GET /api/portal/admin/overview": OVERVIEW }, form: "Administrator sign in",
    signedIn: () => session({ id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" }) }],
];
let server;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2026-12-22T09:00:00Z"));
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const h1 = () => document.querySelector("h1").textContent;
const html = () => document.documentElement.outerHTML;
async function open(kind, it, answers) {
  server = portalServer({ ...it.pages, [it.asks]: answers, [it.out]: { status: 204 } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter(kind);
  await wait(200);
}
const goOn = async () => {
  buttonsIn(document.getElementById("view")).find((b) => b.textContent === "Continue as that account").click();
  await wait(200);
};

describe.each(KINDS)("%s: the browser's session is another account's, and has ended", (kind, it) => {
  test("continuing as that account leads to the sign-in form: nothing of its end is told, its cookies stay", async () => {
    await open(kind, it, [it.signedIn(), it.signedIn(), OTHER, BOBS_END]);
    await wait(MIN);
    expect(h1()).toBe("Signed in to another account");
    await goOn();
    expect(h1()).toBe(it.form);
    expect(region("say")).toBe(ENDED_THERE);
    for (const words of ["Edge on Windows", WHERE.network, "somewhere else"]) expect(html()).not.toContain(words);
    expect(server.sent(it.out)).toEqual([]);
  });

  test("busy at first: \"Try again\" is still that way, and tells no more", async () => {
    await open(kind, it, [it.signedIn(), it.signedIn(), OTHER,
      { status: 503, body: { detail: "The server is busy - try again in a moment." } }, BOBS_END]);
    await wait(MIN);
    await goOn();
    expect(h1()).toBe("Your sign-in could not be checked");
    buttonsIn(document.getElementById("view")).find((b) => b.textContent === "Try again").click();
    await wait(200);
    expect(h1()).toBe(it.form);
    expect(html()).not.toContain(WHERE.network);
    expect(server.sent(it.out)).toEqual([]);
  });

  test("no sign-in there at all: the form, as before", async () => {
    await open(kind, it, [it.signedIn(), it.signedIn(), OTHER, signedOut()]);
    await wait(MIN);
    await goOn();
    expect(h1()).toBe(it.form);
    expect(region("say")).toBe("");
  });

  test("the end screen's quiet sign-out names the account this tab showed", async () => {
    await open(kind, it, [it.signedIn(), it.signedIn(), BOBS_END]);
    await wait(MIN);
    expect(h1()).toBe("You are signed out");
    const [forget] = server.sent(it.out);
    expect(forget.query.get("ended")).toBe("1");
    expect(forget.headers["X-Portal-As"]).toBe(it.id);
  });

  test("a page load that finds the end is told it, and names nobody: the tab showed no account", async () => {
    await open(kind, it, BOBS_END);
    expect(h1()).toBe("You are signed out");
    expect(html()).toContain(WHERE.network);
    expect(server.sent(it.out)[0].headers).not.toHaveProperty("X-Portal-As");
  });
});
