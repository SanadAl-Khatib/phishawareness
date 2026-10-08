import { afterEach, describe, expect, test, vi } from "vitest";
import {
  ApiError, completeLink, createOrganisation, downloadEmployeesCsv, forgotPassword, getSession,
  importRoster, inspectLink, inviteUser, listOrganisations, listUsers, login, logout,
  resendInvite, seedSample, sendResetLink, setSession, setupStatus, startSetup,
} from "./api.js";
import { deferred, fakeServer, signIn } from "./test/server.js";

const USERS = "/api/v1/tenants/t1/manage/users";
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
    await vi.advanceTimersByTimeAsync(5000);
    await expect(leaving).resolves.toBeUndefined();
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
  test("sign-in keeps the profile but never the access token", async () => {
    const server = fakeServer({
      "POST /api/v1/auth/login": {
        body: { access_token: "secret-jwt", token_type: "bearer", role: "operator",
                tenant_id: "t1", email: "op@example.test", department_scope: null },
      },
    });
    const profile = await login("op@example.test", "a long passphrase here");
    expect(profile).toEqual({ role: "operator", tenant_id: "t1",
                              email: "op@example.test", department_scope: null });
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
    await expect(logout()).resolves.toBeUndefined();
    expect(getSession()).toBeNull();
  });

  test("a damaged stored session counts as signed out", () => {
    localStorage.setItem("phish_session", "{not json");
    expect(getSession()).toBeNull();
  });
});
