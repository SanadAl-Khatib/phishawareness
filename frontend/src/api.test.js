import { afterEach, describe, expect, test, vi } from "vitest";
import {
  ApiError, completeLink, createOrganisation, deleteUser, downloadEmployeesCsv, forgetThisAccount, forgotPassword,
  getSession, keepSessionDetails,
  getSessionState, importRoster, inspectLink, inviteUser, keepAlive, listOrganisations,
  listServiceTokens, listUsers, login, logout, makeServiceToken, resendInvite, revokeServiceToken,
  seedSample, sendResetLink, setSession, setupStatus, startSetup,
} from "./api.js";
import { deferred, fakeServer, signIn } from "./test/server.js";

const USERS = "/api/v1/tenants/t1/manage/users";
const TOKENS = "/api/v1/tenants/t1/manage/service-tokens";
const BUSY = { status: 503, body: { detail: "The server is busy - try again in a moment." },
               headers: { "Retry-After": "5" } };

describe("refusals", () => {
  test("a refusal shows the server's sentence as it is", async () => {
    fakeServer({ "POST /api/v1/setup": {
      status: 403, body: { detail: "That code is not right - check the server console." } } });
    const err = await startSetup("AAAA-BBBB-CCCC-DDDD", "me@example.test").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(403);
    expect(err.message).toBe("That code is not right - check the server console.");
    expect(err.problems).toEqual([]);
  });

  test("a refused password lists every problem, in the server's order", async () => {
    const problems = ["Use at least 12 characters.", "This password is on a list of leaked ones."];
    fakeServer({ "POST /api/v1/account/link/complete": {
      status: 422, body: { detail: { password: problems } } } });
    const err = await completeLink("t".repeat(43), "short").catch((e) => e);
    expect(err.status).toBe(422);
    expect(err.problems).toEqual(problems);
    expect(err.message).toBe("This password cannot be used.");
  });

  test("a validation list says what is wrong with which field - never [object Object]", async () => {
    fakeServer({ "POST /api/v1/organisations": { status: 422, body: { detail: [
      { loc: ["body", "name"], msg: "Value error, an organisation needs a name", type: "value_error" },
      { loc: ["body", "admin_email"], msg: "Field required", type: "missing" },
    ] } } });
    const err = await createOrganisation("", "").catch((e) => e);
    expect(err.status).toBe(422);
    expect(err.message).toBe("name: an organisation needs a name; admin_email: field required.");
  });

  test("an answer that is not JSON still reads as a sentence", async () => {
    // e.g. the Vite proxy while the backend is down
    vi.stubGlobal("fetch", vi.fn(async () => new Response("Bad Gateway", { status: 502 })));
    const err = await listOrganisations().catch((e) => e);
    expect(err.status).toBe(502);
    expect(err.message).toBe("The server did not answer properly (502) - try again in a moment.");
  });

  test("no connection at all reads as a sentence too", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const err = await setupStatus().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toBe("The server cannot be reached - check the connection and try again.");
  });

  test("a 401 anywhere else signs the console out", async () => {
    fakeServer({ [`GET ${USERS}`]: { status: 401, body: { detail: "Not authenticated" } } });
    signIn({});
    const heard = vi.fn();
    window.addEventListener("phish-unauthorized", heard);
    await listUsers("t1").catch(() => {});
    window.removeEventListener("phish-unauthorized", heard);
    expect(heard).toHaveBeenCalledTimes(1);
    expect(getSession()).toBeNull();
  });
});

describe("a busy server (the super admin's visit note could not be written)", () => {
  afterEach(() => { vi.useRealTimers(); });

  test("is asked once more, after Retry-After", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: [BUSY, { body: [] }] });
    const answer = listUsers("t1");
    await vi.advanceTimersByTimeAsync(4900);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(200);
    await expect(answer).resolves.toEqual([]);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(2);
  });

  test("still busy after that: the calm sentence, and no third try", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: BUSY });
    const answer = listUsers("t1").catch((e) => e);
    await vi.advanceTimersByTimeAsync(60_000);
    const err = await answer;
    expect(err.status).toBe(503);
    expect(err.busy).toBe(true);
    expect(err.message).toBe("The server is busy - try again in a moment.");
    expect(server.sent(`GET ${USERS}`)).toHaveLength(2);
  });

  test("a 503 without Retry-After (the email could not be sent) is not repeated", async () => {
    const server = fakeServer({ [`POST ${USERS}`]: { status: 503, body: {
      detail: "The invitation could not be sent: this server cannot send email yet. Nothing was created." } } });
    const err = await inviteUser("t1", { email: "a@example.test", role: "operator" }).catch((e) => e);
    expect(err.status).toBe(503);
    expect(err.busy).toBe(false);
    expect(server.sent(`POST ${USERS}`)).toHaveLength(1);
  });

  test("only the busy 503 is repeated - a rate limit is not spent again", async () => {
    const server = fakeServer({ [`GET ${USERS}`]: {
      status: 429, body: { detail: "rate limit exceeded - try again shortly" },
      headers: { "Retry-After": "1" } } });
    const err = await listUsers("t1").catch((e) => e);
    expect(err.status).toBe(429);
    expect(err.busy).toBe(false);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);
  });

  test("a 401 on the second try signs out and is not tried again", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: [BUSY, { status: 401, body: { detail: "Not authenticated" } }] });
    signIn({});
    const answer = listUsers("t1").catch((e) => e);
    await vi.advanceTimersByTimeAsync(6000);
    const err = await answer;
    expect(err.status).toBe(401);
    expect(getSession()).toBeNull();
    expect(server.sent(`GET ${USERS}`)).toHaveLength(2);
  });

  test.each([[30, 2], [31, 1]])("Retry-After %i s -> %i request(s): 30 s is the longest wait", async (s, n) => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: [{ ...BUSY, headers: { "Retry-After": String(s) } }, { body: [] }] });
    const answer = listUsers("t1").catch((e) => e);
    await vi.advanceTimersByTimeAsync(31_000);
    await answer;
    expect(server.sent(`GET ${USERS}`)).toHaveLength(n);
  });

  test("an unreasonable Retry-After is not waited for", async () => {
    const server = fakeServer({ [`GET ${USERS}`]: { ...BUSY, headers: { "Retry-After": "3600" } } });
    const err = await listUsers("t1").catch((e) => e);
    expect(err.status).toBe(503);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);
  });
});

describe("answers that are not what the console expects (review FX4)", () => {
  afterEach(() => { vi.useRealTimers(); });
  const html = () => vi.fn(async () => new Response("<!doctype html><html></html>",
    { status: 200, headers: { "Content-Type": "text/html" } }));

  test("a success answer that is not JSON reads as a sentence, not a parser error", async () => {
    vi.stubGlobal("fetch", html());
    const err = await listOrganisations().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe("The server did not answer properly (200) - try again in a moment.");
  });

  test("so does a sign-in answered by something that is not the API", async () => {
    vi.stubGlobal("fetch", html());
    const err = await login("a@example.test", "whatever it is").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe("The server did not answer properly (200) - try again in a moment.");
  });

  test("a roster import that meets a busy server is asked once more", async () => {
    vi.useFakeTimers();
    const route = "POST /api/v1/tenants/t1/manage/employees/import";
    const server = fakeServer({ [route]: [BUSY, { body: { created: 2, updated: 0, skipped: 0 } }] });
    const csv = ["email", "a@example.test"].join(String.fromCharCode(10));
    const answer = importRoster("t1", new File([csv], "roster.csv"));
    await vi.advanceTimersByTimeAsync(5100);
    await expect(answer).resolves.toEqual({ created: 2, updated: 0, skipped: 0 });
    const sent = server.sent(route);
    expect(sent).toHaveLength(2);
    expect(sent[1].body).toBeInstanceOf(FormData);                 // still multipart
    expect(sent[1].headers["Content-Type"]).toBeUndefined();
  });

  test("a CSV export that meets a busy server is asked once more", async () => {
    vi.useFakeTimers();
    const route = "GET /api/v1/tenants/t1/manage/export/employees.csv";
    const server = fakeServer({ [route]: [BUSY, { body: "email,hrs" }] });
    const made = vi.fn(() => "blob:csv");
    const { createObjectURL, revokeObjectURL } = URL;
    URL.createObjectURL = made;
    URL.revokeObjectURL = () => {};
    try {
      const answer = downloadEmployeesCsv("t1");
      await vi.advanceTimersByTimeAsync(5100);
      await answer;
    } finally {
      URL.createObjectURL = createObjectURL;
      URL.revokeObjectURL = revokeObjectURL;
    }
    expect(server.sent(route)).toHaveLength(2);
    expect(made).toHaveBeenCalledTimes(1);
  });
});

describe("why a session ended travels with the sign-out (Phase 6a-1)", () => {
  const IDLE = "You were signed out after 30 minutes without activity. Sign in again.";
  const ELSEWHERE = "You were signed out because this account signed in somewhere else. "
                    + "If that wasn't you, reset your password.";
  const listen = () => {
    const heard = [];
    const on = (e) => heard.push(e.detail);
    window.addEventListener("phish-unauthorized", on);
    return { heard, stop: () => window.removeEventListener("phish-unauthorized", on) };
  };

  test("the console hears the server's code and sentence", async () => {
    fakeServer({ [`GET ${USERS}`]: { status: 401, body: { detail: IDLE, code: "idle" } } });
    signIn({});
    const ears = listen();
    const err = await listUsers("t1").catch((e) => e);
    ears.stop();
    expect(ears.heard).toEqual([{ code: "idle", detail: IDLE, where: null }]);
    expect(err.status).toBe(401);
    expect(err.message).toBe(IDLE);
    expect(getSession()).toBeNull();
  });

  test("signed in elsewhere: when, which browser and which network come along", async () => {
    const where = { at: "2026-10-08T21:05:00+00:00", browser: "Firefox on Windows", network: "203.0.113.0/24" };
    fakeServer({ [`GET ${USERS}`]: { status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere", where } } });
    signIn({});
    const ears = listen();
    await listUsers("t1").catch(() => {});
    ears.stop();
    expect(ears.heard).toEqual([{ code: "signed_in_elsewhere", detail: ELSEWHERE, where }]);
  });

  test("the parts of 'where' are text or nothing - never an object to show", async () => {
    fakeServer({ [`GET ${USERS}`]: { status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere",
                                                            where: { at: 5, browser: { x: 1 }, network: "203.0.113.0/24" } } } });
    signIn({});
    const ears = listen();
    await listUsers("t1").catch(() => {});
    ears.stop();
    expect(ears.heard[0].where).toEqual({ at: null, browser: null, network: "203.0.113.0/24" });
  });

  test.each([
    ["FastAPI's own answer", { status: 401, body: { detail: "Not authenticated" } }],
    ["a code this console does not know", { status: 401, body: { detail: "Something new.", code: "brand_new" } }],
    ["an answer that is not JSON", null],
  ])("%s reads as plainly signed out, with no sentence of the server's", async (_name, answer) => {
    if (answer) fakeServer({ [`GET ${USERS}`]: answer });
    else vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>401</html>", { status: 401 })));
    signIn({});
    const ears = listen();
    await listUsers("t1").catch(() => {});
    ears.stop();
    expect(ears.heard).toEqual([{ code: "signed_out", detail: "", where: null }]);
    expect(getSession()).toBeNull();
  });

  test("a 401 for the account that left meanwhile never signs the next one out (review FX3)", async () => {
    const held = deferred();
    const NEXT = { role: "operator", tenant_id: "t2", email: "next@example.test", department_scope: null };
    fakeServer({ [`GET ${USERS}`]: () => held.promise });
    signIn({});
    const answer = listUsers("t1").catch((e) => e);
    setSession(NEXT);                                         // someone else signs in meanwhile
    const ears = listen();
    held.resolve({ status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
    const err = await answer;
    ears.stop();
    expect(err.status).toBe(401);
    expect(ears.heard).toEqual([]);
    expect(getSession()).toEqual(NEXT);
  });
});

describe("the session's clock", () => {
  const STATE = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null,
                  signed_in_until: "2026-10-09T08:00:00+00:00", idle_until: "2026-10-09T00:30:00+00:00",
                  now: "2026-10-09T00:05:00+00:00" };

  test("asking how long it lasts is a plain GET - nothing that could count as activity", async () => {
    const server = fakeServer({ "GET /api/v1/auth/session": { body: STATE } });
    document.cookie = "pa_csrf=abc123; path=/";
    await expect(getSessionState()).resolves.toEqual(STATE);
    const [sent] = server.sent("GET /api/v1/auth/session");
    expect(sent.body).toBeUndefined();
    expect(sent.headers["X-CSRF-Token"]).toBeUndefined();
  });

  test("staying signed in is a POST with the session's CSRF value", async () => {
    const server = fakeServer({ "POST /api/v1/auth/session/keepalive": { body: STATE } });
    document.cookie = "pa_csrf=abc123; path=/";
    await expect(keepAlive()).resolves.toEqual(STATE);
    expect(server.sent("POST /api/v1/auth/session/keepalive")[0].headers["X-CSRF-Token"]).toBe("abc123");
  });
});

test("a CSV export refused with 401 signs out quietly (nothing to report)", async () => {
  fakeServer({ "GET /api/v1/tenants/t1/manage/export/employees.csv": { status: 401, body: { detail: "Not authenticated" } } });
  signIn({});
  await expect(downloadEmployeesCsv("t1")).resolves.toBeUndefined();
  expect(getSession()).toBeNull();
});

describe("account boundaries (review FX3)", () => {
  afterEach(() => { vi.useRealTimers(); });
  const NEXT = { role: "operator", tenant_id: "t2", email: "next@example.test", department_scope: null };

  test("a busy retry is dropped when another account signed in meanwhile", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: [BUSY, { body: [] }] });
    signIn({});
    const answer = listUsers("t1").catch((e) => e);
    await vi.advanceTimersByTimeAsync(1000);
    setSession(NEXT);                                     // someone else signs in
    await vi.advanceTimersByTimeAsync(5000);
    const err = await answer;
    expect(err.status).toBe(503);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);  // never sent under the new account
  });

  test("a slow sign-out never forgets the account that signed in meanwhile", async () => {
    const held = deferred();
    fakeServer({ "POST /api/v1/auth/logout": () => held.promise });
    signIn({});
    const leaving = logout();
    setSession(NEXT);
    held.resolve({ body: { status: "logged_out" } });
    await leaving;
    expect(getSession()).toEqual(NEXT);
  });

  test("sign-out stops waiting for a server that does not answer", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn((url, opts) => new Promise((_, reject) => {
      opts?.signal?.addEventListener("abort", () => reject(new DOMException("gave up", "AbortError")));
    })));
    signIn({});
    const leaving = logout();
    await vi.advanceTimersByTimeAsync(7999);
    let settled = false;
    leaving.then(() => { settled = true; });
    await vi.advanceTimersByTimeAsync(0);
    expect(settled).toBe(false);                    // longer than the server's own 5 s lock wait
    await vi.advanceTimersByTimeAsync(1);
    await expect(leaving).resolves.toBe("unconfirmed");
    expect(getSession()).toBeNull();
  });
});

describe("a tab acts only for the account it shows (review FX20)", () => {
  const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
  const BOB = { role: "super_admin", tenant_id: null, email: "bob@example.test", department_scope: null };
  const OTHER = "This browser is now signed in to another account.";
  afterEach(() => { vi.useRealTimers(); });
  // another tab of this browser signs in: one session cookie, one stored profile
  const elsewhere = (profile) => localStorage.setItem("phish_session", JSON.stringify(profile));
  function heard() {
    const reasons = [];
    const listen = (e) => reasons.push(e.detail);
    window.addEventListener("phish-unauthorized", listen);
    return { reasons, stop: () => window.removeEventListener("phish-unauthorized", listen) };
  }

  test("a change from a page still showing the account that left is not sent", async () => {
    const server = fakeServer({ [`DELETE ${USERS}/u1`]: { body: { deleted: "u1" } } });
    setSession(ANA);
    elsewhere(BOB);
    const ear = heard();
    let err;
    try {
      err = await deleteUser("t1", "u1").catch((e) => e);
    } finally {
      ear.stop();
    }
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe(OTHER);
    expect(err.status).toBe(401);             // like an ended session: callers add nothing to the screen
    expect(server.sent(`DELETE ${USERS}/u1`)).toHaveLength(0);
    expect(ear.reasons).toEqual([{ code: "other_account", detail: "", where: null }]);
    expect(getSession()).toEqual(BOB);        // the other tab's account stays signed in
  });

  test("nor a question: the page never shows the other account's answers", async () => {
    const server = fakeServer({ [`GET ${USERS}`]: { body: [] } });
    setSession(ANA);
    elsewhere(BOB);
    await expect(listUsers("t1")).rejects.toThrow(OTHER);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(0);
  });

  test("the same person signed in again elsewhere is still this tab's account", async () => {
    const server = fakeServer({ [`DELETE ${USERS}/u1`]: { body: { deleted: "u1" } } });
    setSession(ANA);
    elsewhere({ ...ANA, email: "Ana@Example.test" });
    await deleteUser("t1", "u1");
    expect(server.sent(`DELETE ${USERS}/u1`)).toHaveLength(1);
  });

  test("signed out elsewhere: nothing goes - the tab says it is signed out (re-review L4b)", async () => {
    // after a sign-out the server did not confirm, a live cookie may be someone else's by now
    const server = fakeServer({ [`GET ${USERS}`]: { body: [] } });
    setSession(ANA);
    localStorage.removeItem("phish_session");
    const ear = heard();
    try {
      await expect(listUsers("t1")).rejects.toThrow("You are signed out. Sign in to continue.");
    } finally {
      ear.stop();
    }
    expect(server.sent(`GET ${USERS}`)).toHaveLength(0);
    expect(ear.reasons).toEqual([{ code: "signed_out", detail: "", where: null }]);
  });

  test("its sign-out still asks the server: that session may still be on", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    setSession(ANA);
    localStorage.removeItem("phish_session");
    expect(await logout()).toBe("signed_out");
    expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(1);
  });

  test("a page is the account it opened with - before it has asked anything (re-review L4a)", async () => {
    signIn(ANA);                              // what this page shows when it loads
    vi.resetModules();
    const page = await import("./api.js");
    elsewhere(BOB);                           // e.g. a No-department card, which asks nothing
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    expect(await page.logout()).toBe("other_account");
    expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(0);
    expect(getSession()).toEqual(BOB);
  });

  test("a poll's fresher details are kept - never over another account's sign-in (re-review L4c)", () => {
    setSession(ANA);
    keepSessionDetails({ ...ANA, department_scope: "Finance" });
    expect(getSession()).toEqual({ ...ANA, department_scope: "Finance" });
    elsewhere(BOB);                           // a late answer for Ana lands after Bob signed in
    keepSessionDetails({ ...ANA, department_scope: "Legal" });
    expect(getSession()).toEqual(BOB);
  });

  test("a busy answer may take the server's whole 5 s lock wait: it is still heard (re-review M1)", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn((url, opts) => new Promise((resolve, reject) => {
      opts?.signal?.addEventListener("abort", () => reject(new DOMException("gave up", "AbortError")));
      setTimeout(() => resolve(new Response(JSON.stringify(BUSY.body),
        { status: 503, headers: { "Content-Type": "application/json", ...BUSY.headers } })), 5600);
    })));
    setSession(ANA);
    const leaving = logout();
    await vi.advanceTimersByTimeAsync(6000);
    await expect(leaving).resolves.toBe("busy");
    expect(getSession()).toEqual(ANA);
  });

  // the calls whose proof is a token or a code, never the session cookie (final review FL1)
  const NO_SESSION = [
    ["setupStatus", () => setupStatus(), "GET /api/v1/setup/status", { needed: false }],
    ["startSetup", () => startSetup("123456", "owner@example.test"), "POST /api/v1/setup", { status: "sent" }],
    ["inspectLink", () => inspectLink("T".repeat(43)), "POST /api/v1/account/link/inspect",
     { purpose: "invite", email: "new@example.test" }],
    ["completeLink", () => completeLink("T".repeat(43), "violet-harbor-ceramic-47"),
     "POST /api/v1/account/link/complete", { email: "new@example.test", purpose: "invite" }],
    ["forgotPassword", () => forgotPassword("ana@example.test"), "POST /api/v1/account/forgot", { status: "sent" }],
  ];
  test.each(NO_SESSION.flatMap(([name, ask, key, body]) => [
    [name, "the browser signed out", ask, key, body, null],
    [name, "another account signed in", ask, key, body, BOB],
  ]))("%s needs no session: it goes when %s elsewhere (final review FL1)", async (_, __, ask, key, body, stored) => {
    const server = fakeServer({ [key]: { body } });
    setSession(ANA);
    if (stored) elsewhere(stored);
    else localStorage.removeItem("phish_session");
    const ear = heard();
    try {
      await ask();
    } finally {
      ear.stop();
    }
    expect(server.sent(key)).toHaveLength(1);
    expect(ear.reasons).toEqual([]);
    expect(getSession()).toEqual(stored);
  });

  test("a call that needs no session keeps that through its busy retry (FL1)", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ "POST /api/v1/account/forgot": [BUSY, { body: { status: "sent" } }] });
    setSession(ANA);
    localStorage.removeItem("phish_session");               // signed out elsewhere
    const answer = forgotPassword("ana@example.test");
    await vi.advanceTimersByTimeAsync(6000);
    await expect(answer).resolves.toEqual({ status: "sent" });
    expect(server.sent("POST /api/v1/account/forgot")).toHaveLength(2);
  });

  test("a 401 from a call that needs no session says nothing about this tab's session (FL1)", async () => {
    fakeServer({ "POST /api/v1/account/forgot": { status: 401, body: { detail: "Not authenticated" } } });
    setSession(ANA);
    const ear = heard();
    try {
      await forgotPassword("ana@example.test").catch(() => {});
    } finally {
      ear.stop();
    }
    expect(ear.reasons).toEqual([]);
    expect(getSession()).toEqual(ANA);
  });

  test("a tab that shows no account yet takes the stored one at its first request", async () => {
    const server = fakeServer({ [`GET ${USERS}`]: { body: [] } });
    signIn(ANA);                              // stored before this page asked anything (a reload)
    await listUsers("t1");
    elsewhere(BOB);
    await expect(listUsers("t1")).rejects.toThrow(OTHER);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);
  });

  test("once it has said so, the tab shows no account: a signed-out page's requests still go", async () => {
    const server = fakeServer({ [`DELETE ${USERS}/u1`]: { body: { deleted: "u1" } },
                                "POST /api/v1/account/forgot": { body: { status: "sent" } } });
    setSession(ANA);
    elsewhere(BOB);
    await deleteUser("t1", "u1").catch(() => {});
    await forgotPassword("ana@example.test");
    expect(server.sent("POST /api/v1/account/forgot")).toHaveLength(1);
  });

  test("a busy retry is dropped once the page has heard of the other account", async () => {
    vi.useFakeTimers();
    const server = fakeServer({ [`GET ${USERS}`]: [BUSY, { body: [] }] });
    setSession(ANA);
    const answer = listUsers("t1").catch((e) => e);
    await vi.advanceTimersByTimeAsync(1000);
    elsewhere(BOB);
    forgetThisAccount();                      // the poll heard Bob (App's otherAccount)
    await vi.advanceTimersByTimeAsync(5000);
    expect((await answer).status).toBe(503);
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);
  });

  test("a sign-out that would end the OTHER account's session is not sent", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
                                "POST /api/v1/account/forgot": { body: { status: "sent" } } });
    setSession(ANA);
    elsewhere(BOB);
    expect(await logout()).toBe("other_account");
    expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(0);
    expect(getSession()).toEqual(BOB);
    await forgotPassword("ana@example.test");      // the tab shows no account now
    expect(server.sent("POST /api/v1/account/forgot")).toHaveLength(1);
  });

  test("a sign-out the server was too busy for did not happen: the session stays (review FX3)", async () => {
    fakeServer({ "POST /api/v1/auth/logout": BUSY });
    setSession(ANA);
    expect(await logout()).toBe("busy");
    expect(getSession()).toEqual(ANA);
  });

  test("busy, but this account had already left: nothing to come back to", async () => {
    const held = deferred();
    fakeServer({ "POST /api/v1/auth/logout": () => held.promise });
    setSession(ANA);
    const leaving = logout();
    setSession(null);                         // e.g. a 401 meanwhile
    held.resolve(BUSY);
    expect(await leaving).toBe("signed_out");
  });

  test.each([
    [{ body: { status: "logged_out" } }, "signed_out"],
    [{ status: 401, body: { detail: "Signed out.", code: "signed_out" } }, "signed_out"],
    [{ status: 403, body: { detail: "missing or invalid CSRF token" } }, "unconfirmed"],
    [{ status: 500, body: { detail: "boom" } }, "unconfirmed"],
    [{ status: 503, body: { detail: "Service Unavailable" } }, "unconfirmed"],   // no Retry-After: a proxy's page
  ])("a sign-out answered %o is %s - and forgotten here", async (answer, outcome) => {
    fakeServer({ "POST /api/v1/auth/logout": answer });
    setSession(ANA);
    expect(await logout()).toBe(outcome);
    expect(getSession()).toBeNull();
  });
});

describe("sign-in refusals", () => {
  test("a wrong password (or any account that cannot sign in) reads the same", async () => {
    fakeServer({ "POST /api/v1/auth/login": { status: 401, body: { detail: "incorrect email or password" } } });
    const err = await login("a@example.test", "wrong").catch((e) => e);
    expect(err.status).toBe(401);
    expect(err.message).toBe("Incorrect email or password.");
  });

  test("too many attempts says so instead of 'incorrect password'", async () => {
    fakeServer({ "POST /api/v1/auth/login": {
      status: 429, body: { detail: "rate limit exceeded - try again shortly" } } });
    const err = await login("a@example.test", "whatever").catch((e) => e);
    expect(err.status).toBe(429);
    expect(err.message).toBe("rate limit exceeded - try again shortly");
  });
});

describe("account calls send what the backend expects", () => {
  const TOKEN = "k".repeat(43);
  test.each([
    ["setup status", () => setupStatus(), "GET /api/v1/setup/status", undefined],
    ["start setup", () => startSetup("abcd efgh ijkl mnop", "me@example.test"),
     "POST /api/v1/setup", { code: "abcd efgh ijkl mnop", email: "me@example.test" }],
    ["inspect a link", () => inspectLink(TOKEN), "POST /api/v1/account/link/inspect", { token: TOKEN }],
    ["complete a link", () => completeLink(TOKEN, "pw"),
     "POST /api/v1/account/link/complete", { token: TOKEN, password: "pw" }],
    ["forgot password", () => forgotPassword("me@example.test"),
     "POST /api/v1/account/forgot", { email: "me@example.test" }],
    ["list organisations", () => listOrganisations(), "GET /api/v1/organisations", undefined],
    ["create an organisation", () => createOrganisation("Northwind", "boss@example.test"),
     "POST /api/v1/organisations", { name: "Northwind", admin_email: "boss@example.test" }],
    ["load sample data", () => seedSample(), "POST /api/v1/seed/synthetic",
     { n_employees: 60, n_campaigns: 8 }],
    ["invite", () => inviteUser("t1", { email: "a@example.test", role: "dept_viewer", department_scope: "Finance" }),
     `POST ${USERS}`, { email: "a@example.test", role: "dept_viewer", department_scope: "Finance" }],
    ["resend an invitation", () => resendInvite("t1", "u1"), `POST ${USERS}/u1/resend-invite`, undefined],
    ["send a reset link", () => sendResetLink("t1", "u1"), `POST ${USERS}/u1/reset-password`, undefined],
    ["list service tokens", () => listServiceTokens("t1"), `GET ${TOKENS}`, undefined],
    ["make a service token",
     () => makeServiceToken("t1", { name: "Nightly import", scopes: ["events:write"], expires_in_days: 90 }),
     `POST ${TOKENS}`, { name: "Nightly import", scopes: ["events:write"], expires_in_days: 90 }],
    ["revoke a service token", () => revokeServiceToken("t1", "st1"), `DELETE ${TOKENS}/st1`, undefined],
  ])("%s", async (_name, call, route, body) => {
    const server = fakeServer({ [route]: { body: {} } });
    await call();
    const [sent] = server.sent(route);
    expect(sent).toBeDefined();
    if (body === undefined) expect(sent.body).toBeUndefined();
    else expect(sent.json()).toEqual(body);
  });
});

describe("session", () => {
  test("sign-in answers the profile, and sends the form the backend expects", async () => {
    const server = fakeServer({
      "POST /api/v1/auth/login": {
        body: { role: "operator",
                tenant_id: "t1", email: "op@example.test", department_scope: null,
                signed_in_until: "2026-10-09T08:00:00+00:00" },
      },
    });
    const profile = await login("op@example.test", "a long passphrase here");
    expect(profile).toEqual({ role: "operator", tenant_id: "t1", email: "op@example.test",
                              department_scope: null, signed_in_until: "2026-10-09T08:00:00+00:00" });
    const sent = server.sent("POST /api/v1/auth/login")[0].form();
    expect(sent.get("username")).toBe("op@example.test");
    expect(sent.get("password")).toBe("a long passphrase here");
  });

  test("sign-out sends the CSRF header and forgets the session", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    document.cookie = "pa_csrf=abc123; path=/";
    signIn({});
    await logout();
    expect(server.sent("POST /api/v1/auth/logout")[0].headers["X-CSRF-Token"]).toBe("abc123");
    expect(getSession()).toBeNull();
  });

  test("the CSRF value comes from the session's cookie, never the old sign-in's", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    document.cookie = "csrf_token=from-the-old-jwt-sign-in; path=/";
    signIn({});
    await logout();
    expect(server.sent("POST /api/v1/auth/logout")[0].headers["X-CSRF-Token"]).toBeUndefined();
  });

  test("in production the __Host- CSRF cookie is the one sent", async () => {
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    const jar = vi.spyOn(Document.prototype, "cookie", "get")
      .mockReturnValue("pa_csrf=stale; __Host-pa_csrf=prod-value");
    try {
      signIn({});
      await logout();
    } finally {
      jar.mockRestore();
    }
    expect(server.sent("POST /api/v1/auth/logout")[0].headers["X-CSRF-Token"]).toBe("prod-value");
  });

  test("sign-out without a connection still forgets the session, and never throws", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    signIn({});
    await expect(logout()).resolves.toBe("unconfirmed");
    expect(getSession()).toBeNull();
  });

  test("a damaged stored session counts as signed out", () => {
    localStorage.setItem("phish_session", "{not json");
    expect(getSession()).toBeNull();
  });
});
