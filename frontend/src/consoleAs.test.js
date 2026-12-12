// Phase 8, AS (N1005 - the security review's RS1, its rest; the server's half is the backend's): every request that
// goes with this tab's account names it - `X-Console-As`, the address percent-encoded as UTF-8 - and the server
// refuses another account's session with 409 `other_account` before anything happens there. That answer is the
// console's own "another account": the tab stops and says so once, signs nobody out and leaves the stored profile
// alone; a late one for an account that has left this tab meanwhile does nothing. A request without a session never
// names an account. Last night's set-up marker (`phish_signing_in`, RS1's client half) is gone with the server's
// rule (N1017): a key left in a browser is removed when a page opens, and never read. Only fetch is replaced.
import { afterEach, describe, expect, test, vi } from "vitest";
import { cancelSignIn, downloadEmployeesCsv, forgotPassword, getSession, getSessionState, getSummary, importRoster,
         login, logout, recompute, sendCode, setSession, setupStatus, signInState, whoseSessionNow } from "./api.js";
import { deferred, fakeServer } from "./test/server.js";

const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BOB = { role: "org_admin", tenant_id: "t1", email: "bob@example.test", department_scope: null };
const AS = "X-Console-As";
const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const RECOMPUTE = "POST /api/v1/tenants/t1/recompute";
const SESSION = "GET /api/v1/auth/session";
const EXPORT = "GET /api/v1/tenants/t1/manage/export/employees.csv";
const IMPORT = "POST /api/v1/tenants/t1/manage/employees/import";
const LOGOUT = "POST /api/v1/auth/logout";
const REFUSED = { status: 409, body: { detail: "This browser is now signed in to another account.",
                                       code: "other_account" } };
const OTHER_ACCOUNT = "This browser is now signed in to another account.";
// another tab of this browser: one session cookie, one stored profile
const elsewhere = (profile) => localStorage.setItem("phish_session", JSON.stringify(profile));
const named = (server, key) => server.sent(key).map((r) => r.headers[AS]);
let ear = null;
function heard() {
  const reasons = [];
  const listen = (e) => reasons.push(e.detail);
  window.addEventListener("phish-unauthorized", listen);
  ear = () => window.removeEventListener("phish-unauthorized", listen);
  return reasons;
}
afterEach(() => { ear?.(); ear = null; });

describe("every request that goes with this tab's account names it (N1005)", () => {
  test("a read, a change, the session's own question, the import, the export, the sign-out", async () => {
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    const server = fakeServer({ [SUMMARY]: { body: {} }, [RECOMPUTE]: { body: {} }, [IMPORT]: { body: {} },
                                [EXPORT]: { body: "" }, [LOGOUT]: { body: { status: "logged_out" } } });
    setSession(ANA);
    await Promise.allSettled([getSummary("t1"), recompute("t1"), getSessionState(),
                              importRoster("t1", new File(["a,b"], "roster.csv")), downloadEmployeesCsv("t1")]);
    await logout();
    for (const key of [SUMMARY, RECOMPUTE, SESSION, IMPORT, EXPORT, LOGOUT]) {
      expect(named(server, key), key).toEqual([encodeURIComponent(ANA.email)]);
    }
  });

  test("any address fits the header: percent-encoded as UTF-8 - plain ASCII - read back as it was", async () => {
    const zoe = { ...ANA, email: "zoë.o'brien+risk@bücher.example" };
    const server = fakeServer({ [SUMMARY]: { body: {} } });
    setSession(zoe);
    await Promise.allSettled([getSummary("t1")]);
    const [value] = named(server, SUMMARY);
    expect(value).toMatch(/^[\x21-\x7e]+$/);
    expect(decodeURIComponent(value)).toBe(zoe.email);
  });

  test("a request without a session never names an account - the sign-in's steps, set-up, links, whose session", async () => {
    const server = fakeServer({
      "GET /api/v1/setup/status": { body: { needed: false } }, "POST /api/v1/account/forgot": { body: {} },
      [SESSION]: { body: { ...ANA } }, "GET /api/v1/auth/login/state": { body: {} },
      "POST /api/v1/auth/login": { body: {} }, "POST /api/v1/auth/login/code": { body: {} },
      "POST /api/v1/auth/login/cancel": { body: {} } });
    setSession(ANA);
    await Promise.allSettled([setupStatus(), forgotPassword(ANA.email), whoseSessionNow(ANA.email), signInState(),
                              login(ANA.email, "a long passphrase"), sendCode("123456"), cancelSignIn()]);
    expect(server.requests).toHaveLength(7);
    for (const r of server.requests) expect(r.headers[AS], `${r.method} ${r.path}`).toBeUndefined();
  });
});

describe("the server's 409 for another account's session: the tab stops as when it finds it itself (N1005)", () => {
  // RS1's case: another tab's set-up ("Save your recovery codes") holds the cookie - the stored profile is still
  // this tab's, so only the server can tell
  test("the browser's cookie is another account's: the read goes, the 409 stops the tab - said once, nobody signed "
    + "out, the stored profile left alone, nothing more sent", async () => {
    const server = fakeServer({ [SUMMARY]: REFUSED, [LOGOUT]: { body: { status: "logged_out" } } });
    setSession(ANA);
    const said = heard();
    await expect(getSummary("t1")).rejects.toMatchObject({ status: 401, message: OTHER_ACCOUNT });
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(ANA);
    await Promise.allSettled([getSummary("t1"), recompute("t1")]);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(server.sent(RECOMPUTE)).toHaveLength(0);
    expect(server.sent(LOGOUT)).toHaveLength(0);
  });

  test("the request already on its way when another tab signs in: its 409 ends the tab as the client-side check "
    + "does - said once, the other tab's account stays", async () => {
    const late = deferred();
    const server = fakeServer({ [SUMMARY]: [() => late.promise, { body: {} }], [RECOMPUTE]: { body: {} } });
    setSession(ANA);
    const said = heard();
    const read = getSummary("t1");
    elsewhere(BOB);                     // another tab's sign-in: the cookie is Bob's now
    late.resolve(REFUSED);
    await expect(read).rejects.toMatchObject({ status: 401, message: OTHER_ACCOUNT });
    await Promise.allSettled([getSummary("t1"), recompute("t1")]);
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(BOB);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(server.sent(RECOMPUTE)).toHaveLength(0);
  });

  test("several on their way: the first 409 says it, the rest say nothing", async () => {
    const server = fakeServer({ [SUMMARY]: REFUSED, [RECOMPUTE]: REFUSED });
    setSession(ANA);
    const said = heard();
    await Promise.allSettled([getSummary("t1"), recompute("t1"), getSummary("t1")]);
    expect(server.sent(SUMMARY)).toHaveLength(2);
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
  });

  test("a late 409 for an account that has left this tab meanwhile does nothing - the next account goes on",
    async () => {
      const late = deferred();
      const server = fakeServer({ [SUMMARY]: [() => late.promise, { body: {} }] });
      setSession(ANA);
      const said = heard();
      const read = getSummary("t1");
      setSession(BOB);                  // Bob signed in in THIS tab meanwhile
      late.resolve(REFUSED);
      await expect(read).rejects.toMatchObject({ status: 409 });
      expect(said).toEqual([]);
      expect(getSession()).toEqual(BOB);
      await Promise.allSettled([getSummary("t1")]);
      expect(named(server, SUMMARY)).toEqual([encodeURIComponent(ANA.email), encodeURIComponent(BOB.email)]);
    });

  test("a 409 of another kind (a conflict of the change itself) is a plain refusal: nothing ends", async () => {
    const server = fakeServer({ [RECOMPUTE]: { status: 409, body: { detail: "A recompute is already running." } },
                                [SUMMARY]: { body: {} } });
    setSession(ANA);
    const said = heard();
    await expect(recompute("t1")).rejects.toMatchObject({ status: 409, message: "A recompute is already running." });
    await Promise.allSettled([getSummary("t1")]);
    expect(said).toEqual([]);
    expect(server.sent(SUMMARY)).toHaveLength(1);
  });

  test("a sign-out refused so: \"other_account\" - that account stays signed in, the stored profile left alone",
    async () => {
      const server = fakeServer({ [LOGOUT]: REFUSED, [SUMMARY]: { body: {} } });
      setSession(ANA);
      expect(await logout()).toBe("other_account");
      expect(getSession()).toEqual(ANA);
      await Promise.allSettled([getSummary("t1")]);
      expect(server.sent(SUMMARY)).toHaveLength(0);           // this tab is nobody's now: nothing more goes
    });
});

// a read paused for the owner's code (N19) is asked again when the tab is shown (FX16's probe)
describe("the paused read asked again when the tab is shown", () => {
  const PAUSED = { status: 401, body: { detail: "Type the code from your app to go on.", code: "confirm_again" } };
  function shownAgain() {
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
  }

  // the question is up: the read waits on it
  const pausedRead = async () => {
    const asked = vi.fn();
    window.addEventListener("phish-confirm-again", asked);
    const read = getSummary("t1").catch((e) => e);
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    window.removeEventListener("phish-confirm-again", asked);
    return { read };                    // in an object: awaiting this must not wait for the read itself
  };

  test("names this tab's account too", async () => {
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: {} }] });
    setSession(ANA);
    const { read } = await pausedRead();
    shownAgain();
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(2));
    await read;
    expect(named(server, SUMMARY)).toEqual([encodeURIComponent(ANA.email), encodeURIComponent(ANA.email)]);
  });

  test("refused as another account's (409): the tab stops, said once, and the paused read ends", async () => {
    fakeServer({ [SUMMARY]: [PAUSED, REFUSED] });
    setSession(ANA);
    const said = heard();
    const { read } = await pausedRead();
    shownAgain();
    expect((await read).status).toBe(401);
    expect(said).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(ANA);
  });
});

describe("the set-up's marker is gone (N1017)", () => {
  test("a key left in this browser by last night's build is removed when a page opens - and never read", async () => {
    localStorage.setItem("phish_signing_in", BOB.email);
    vi.resetModules();
    const page = await import("./api.js");
    expect(localStorage.getItem("phish_signing_in")).toBeNull();
    const server = fakeServer({ [SUMMARY]: { body: {} } });
    page.setSession(ANA);
    localStorage.setItem("phish_signing_in", BOB.email);     // a tab of last night's build, still open, writes it
    await Promise.allSettled([page.getSummary("t1")]);
    expect(server.sent(SUMMARY)).toHaveLength(1);              // never read: the server's rule decides
  });
});
