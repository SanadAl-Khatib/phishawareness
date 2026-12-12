// Block stops a sign-in once its password and code were right (Phase 7b, N190); when that code was a RECOVERY
// code, it is used up (C1 - the manager's N645): the refusal (403 `needs_approval`) carries `recovery_used: true`
// at the top level of its body, and the page says the server's sentence, then - after one space, in the same
// alert - "The recovery code you typed is used up and will not work again." Only `true` itself counts; without it
// (the authenticator's code, an older portal or PhishAwareness) the server's sentence is said alone, as before.
// Nothing else on the screen changes. The employee's sign-in and the administrator's.
import { loadPortal, portalServer, region, signedOut, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-27T09:00:00Z");
const MIN = 60_000;
const EMP_SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const LOGIN = "POST /api/portal/auth/login";
const CODE = "POST /api/portal/auth/login/code";
const ADM_LOGIN = "POST /api/portal/admin/auth/login";
const EMAIL = "ann@example.test";
const ADMIN_EMAIL = "boss@acme.test";
// the portal's words (routes_employee.NEEDS_APPROVAL; the backend's for an administrator are passed on as they come)
const NEEDS = "This sign-in is from outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told - sign in again once they have approved it.";
const USED_UP = "The recovery code you typed is used up and will not work again.";
const WRONG_RECOVERY = "That recovery code is not right - check it and type it again.";
const RECOVERY_CODE = "7KQ2-M9XD";
const stopped = (extra = {}) => ({ status: 403, body: { detail: NEEDS, code: "needs_approval", ...extra } });
let server, page, heard;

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

const heading = () => document.querySelector("#view h1");
function submit(values) {
  for (const [id, value] of Object.entries(values)) document.getElementById(id).value = value;
  document.querySelector("#view form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
  return wait(200);
}
// What the page's alert region takes from now on - each text it is given (an emptying is not one).
function listen() {
  heard = [];
  const oops = document.getElementById("oops");
  new MutationObserver(() => { if (oops.textContent) heard.push(oops.textContent); })
    .observe(oops, { childList: true, characterData: true, subtree: true });
}
// The employee: the password was right, the code step is on screen (the authenticator's, or a recovery code's).
async function codeStep(answer, { recovery = true } = {}) {
  server = portalServer({
    [EMP_SESSION]: signedOut(),
    [LOGIN]: () => {
      document.cookie = "portal_pending_csrf=proof-1; path=/";
      return { body: { next: "code", email: EMAIL,
                       expires_at: new Date(T0 + 5 * MIN).toISOString().replace("Z", "+00:00") } };
    },
    [CODE]: answer,
  });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await submit({ le: EMAIL, lp: "correct horse battery staple" });
  if (recovery) {
    [...document.querySelectorAll("#view button, #sideNav button")].find((b) => b.textContent === "Use a recovery code").click();
    await wait(200);
    expect(document.getElementById("cs-hint")).not.toBeNull();       // the recovery code's field
  }
}
async function adminForm(answer) {
  server = portalServer({ [ADM_SESSION]: signedOut(), [ADM_LOGIN]: answer });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
const NOT_TRUE = [["false", false], ["null", null], ["the string \"true\"", "true"], ["1", 1], ["an object", {}],
                  ["a list", [true]]];

describe("the employee's sign-in", () => {
  test("a recovery code: the server's sentence, then that it is used up - one alert, back to the password",
    async () => {
      await codeStep(stopped({ recovery_used: true }));
      listen();
      await submit({ cs: RECOVERY_CODE });
      expect(server.sent(CODE)).toHaveLength(1);
      expect(heading().textContent).toBe("Sign in");
      expect(document.getElementById("le").value).toBe(EMAIL);          // the address kept, as before
      expect(region("oops")).toBe(`${NEEDS} ${USED_UP}`);
      expect(heard).toEqual([`${NEEDS} ${USED_UP}`]);                   // said once, together
      expect(region("say")).toBe("");
      expect(document.activeElement).toBe(heading());
    });

  test("the authenticator's code (no key): the server's sentence alone, as before", async () => {
    await codeStep(stopped(), { recovery: false });
    listen();
    await submit({ cs: "123456" });
    expect(heading().textContent).toBe("Sign in");
    expect(region("oops")).toBe(NEEDS);
    expect(heard).toEqual([NEEDS]);
  });

  test.each(NOT_TRUE)("recovery_used %s - not true itself: the server's sentence alone", async (_, value) => {
    await codeStep(stopped({ recovery_used: value }));
    await submit({ cs: RECOVERY_CODE });
    expect(region("oops")).toBe(NEEDS);
  });

  test("a server sentence with no words: that the recovery code is used up, alone", async () => {
    await codeStep({ status: 403, body: { detail: "", code: "needs_approval", recovery_used: true } });
    listen();
    await submit({ cs: RECOVERY_CODE });
    expect(heading().textContent).toBe("Sign in");
    expect(region("oops")).toBe(USED_UP);
    expect(heard).toEqual([USED_UP]);
  });

  test("another refusal that carries the key says its own words only (a wrong recovery code)", async () => {
    await codeStep({ status: 403, body: { detail: "That code is not right.", code: "wrong_code", recovery_used: true } });
    await submit({ cs: RECOVERY_CODE });
    expect(heading().textContent).toBe("Enter your code");
    expect(document.getElementById("cs-error").textContent).toBe(WRONG_RECOVERY);
    expect(document.body.textContent).not.toContain(USED_UP);
  });
});

describe("the administrator's sign-in", () => {
  test("a recovery code: the server's sentence, then that it is used up - one alert; the password and code emptied",
    async () => {
      await adminForm(stopped({ recovery_used: true }));
      listen();
      await submit({ ae: ADMIN_EMAIL, ap: "correct horse battery staple", ac: RECOVERY_CODE });
      expect(server.sent(ADM_LOGIN)).toHaveLength(1);
      expect(region("oops")).toBe(`${NEEDS} ${USED_UP}`);
      expect(heard).toEqual([`${NEEDS} ${USED_UP}`]);
      expect(heading().textContent).toBe("Administrator sign in");
      expect(document.getElementById("ae").value).toBe(ADMIN_EMAIL);    // as before
      expect(document.getElementById("ap").value).toBe("");
      expect(document.getElementById("ac").value).toBe("");
    });

  test("the authenticator's code (no key): the server's sentence alone, as before", async () => {
    await adminForm(stopped());
    listen();
    await submit({ ae: ADMIN_EMAIL, ap: "correct horse battery staple", ac: "123456" });
    expect(region("oops")).toBe(NEEDS);
    expect(heard).toEqual([NEEDS]);
  });

  test.each(NOT_TRUE)("recovery_used %s - not true itself: the server's sentence alone", async (_, value) => {
    await adminForm(stopped({ recovery_used: value }));
    await submit({ ae: ADMIN_EMAIL, ap: "correct horse battery staple", ac: RECOVERY_CODE });
    expect(region("oops")).toBe(NEEDS);
  });

  test("a server sentence with no words: that the recovery code is used up, alone", async () => {
    await adminForm({ status: 403, body: { detail: "", code: "needs_approval", recovery_used: true } });
    listen();
    await submit({ ae: ADMIN_EMAIL, ap: "correct horse battery staple", ac: RECOVERY_CODE });
    expect(region("oops")).toBe(USED_UP);
    expect(heard).toEqual([USED_UP]);
  });

  test("another refusal that carries the key says its own words only; what was typed stays (as before)",
    async () => {
      await adminForm({ status: 401, body: { detail: "Incorrect email, password or code.", recovery_used: true } });
      await submit({ ae: ADMIN_EMAIL, ap: "x", ac: RECOVERY_CODE });
      expect(region("oops")).toBe("Incorrect email, password or code.");
      expect(document.getElementById("ap").value).toBe("x");
      expect(document.getElementById("ac").value).toBe(RECOVERY_CODE);
    });
});
