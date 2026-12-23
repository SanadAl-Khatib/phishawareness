// A session that ended, shown in the portal (Phase 6a-2 step 7 + the review
// round): the signed-out screen says why (and, for a newer sign-in, where it
// came from) - and then this browser forgets that sign-in, or the same screen
// with the previous user's details would come back at every visit for hours.
import {
  MIN, NETWORK, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait,
} from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const EMP_OUT = "POST /api/portal/auth/logout";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADM_OUT = "POST /api/portal/admin/auth/logout";
const WHERE = { at: "2026-10-10T08:59:00+00:00", browser: "Edge on Windows", network: "203.0.113.0/24" };
const ELSEWHERE = signedOut("signed_in_elsewhere",
  "You were signed out because this account signed in somewhere else.", WHERE);
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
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

async function start(kind, routes) {
  server = portalServer(routes);
  page = loadPortal();
  page.App.boot();
  page.App.enter(kind);
  await wait(0);
}

// Review C2: a page load whose question got no usable answer - the sign-in
// form replaced the reason within 100 ms; a signed-in user saw the form.
describe("when the page cannot check whether it is signed in", () => {
  test("it says so and offers to try again", async () => {
    await start("employee", { [EMP_SESSION]: [
      { status: 503, body: { detail: "The server is busy - try again in a moment." } }, session()],
      ...employeePages() });
    await wait(200);
    expect(document.querySelector("h1").textContent).toBe("Your sign-in could not be checked");
    expect(region("oops")).toBe("The server is busy - try again in a moment.");
    expect(document.activeElement.textContent).toBe("Your sign-in could not be checked");
    [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again").click();
    await wait(200);
    expect(document.querySelector("h1").textContent).toBe("My training");
  });

  test("no answer at all: in words, and the way to the sign-in form", async () => {
    await start("admin", { [ADM_SESSION]: NETWORK });
    await wait(200);
    expect(region("oops")).toBe("The portal did not answer.");
    [...document.querySelectorAll("button")].find((b) => b.textContent === "Sign in").click();
    await wait(0);
    expect(document.querySelector("h1").textContent).toBe("Administrator sign in");
  });
});

// Review C7: the screen said where the newer sign-in came from; the alert
// read out did not.
test("the alert says where the newer sign-in came from, as the screen does", async () => {
  await start("employee", { [EMP_SESSION]: ELSEWHERE, [EMP_OUT]: { status: 204 } });
  await wait(200);
  const where = "That sign-in was at 10 October 2026 at 08:59 from Edge on Windows (network 203.0.113.0/24).";
  expect(document.querySelector(".card").textContent).toContain(where);
  expect(region("oops")).toBe(
    `You were signed out because this account signed in somewhere else. ${where}`);
});

test("an ended session without a where: the alert is its reason alone", async () => {
  await start("employee", { [EMP_SESSION]: signedOut("idle", "You were signed out after 30 minutes without activity."),
                            [EMP_OUT]: { status: 204 } });
  await wait(200);
  expect(region("oops")).toBe("You were signed out after 30 minutes without activity.");
});

// Review C6: "Continue" reloaded to the start page - not "that account" -
// and "sign out there" offered nothing to do it with.
test("another account in this browser: Continue as that account opens its screens", async () => {
  await start("employee", { ...employeePages(), [EMP_SESSION]: session(),
                            "POST /api/portal/policies/p1/ack": { status: 409, body: {
                              detail: "This browser is now signed in to another account.",
                              code: "other_account" } } });
  page.Emp.ackPolicy("p1");
  await wait(200);
  expect(document.querySelector("h1").textContent).toBe("Signed in to another account");
  server.on(EMP_SESSION, session({ id: "u2", email: "bob@example.test" }));
  server.on("GET /api/portal/me", { body: { ...employeePages()["GET /api/portal/me"].body,
                                            id: "u2", email: "bob@example.test" } });
  const asked = server.sent(EMP_SESSION).length;
  [...document.querySelectorAll("button")].find((b) => b.textContent === "Continue as that account").click();
  await wait(200);
  const [question] = server.sent(EMP_SESSION).slice(asked);
  expect(question.headers).not.toHaveProperty("X-Portal-As");      // whoever it is now
  expect(document.querySelector("h1").textContent).toBe("My training");
  expect(document.getElementById("who").textContent).toBe("bob@example.test");
});

describe("after saying why, the browser forgets that sign-in (review CR-L5)", () => {
  // (as the account the tab showed since the final security review's po-auth-4: other-account-ended.test.js)
  test("an employee's: ?ended=1 with this page's CSRF value, as the account this tab showed", async () => {
    await start("employee", { ...employeePages(), [EMP_SESSION]: [session(), session(), ELSEWHERE],
                              [EMP_OUT]: { status: 204 } });
    await wait(MIN + 200);
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
    const [forget] = server.sent(EMP_OUT);
    expect(forget.query.get("ended")).toBe("1");
    expect(forget.headers["X-CSRF-Token"]).toBe("csrf-emp");
    expect(forget.headers["X-Portal-As"]).toBe("u1");
  });

  test("an administrator's too", async () => {
    await start("admin", {
      [ADM_SESSION]: [session(BOSS), session(BOSS), ELSEWHERE],
      "GET /api/portal/admin/overview": OVERVIEW, [ADM_OUT]: { status: 204 } });
    await wait(MIN + 200);
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
    expect(server.sent(ADM_OUT)[0].query.get("ended")).toBe("1");
    expect(server.sent(ADM_OUT)[0].headers["X-CSRF-Token"]).toBe("csrf-adm");
  });

  test("a page load that finds an ended sign-in forgets it too", async () => {
    await start("employee", { [EMP_SESSION]: ELSEWHERE, [EMP_OUT]: { status: 204 } });
    await wait(200);
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
    expect(server.sent(EMP_OUT)).toHaveLength(1);
  });

  test("a failure to forget changes nothing on the screen", async () => {
    await start("employee", { [EMP_SESSION]: ELSEWHERE, [EMP_OUT]: { status: 503, body: {} } });
    await wait(200);
    expect(document.querySelector("h1").textContent).toBe("You are signed out");
    expect(region("oops")).toMatch(/^You were signed out because this account signed in somewhere else\./);
  });
});
