// The api.js calls of two-step sign-in (Phase 6b): the password answers a
// STEP, never a profile; the second step travels on the unfinished sign-in's
// own cookies; a refused code says what it is without signing anyone out.
import { describe, expect, test, vi } from "vitest";
import {
  ApiError, cancelSignIn, confirmTwoStep, getSession, getTwoStep, hasUnfinishedSignIn, login,
  renewRecoveryCodes, replaceCancel, replaceConfirm, replaceStart, resetTwoStep, sendCode, setSession, signInState, startTwoStep,
} from "./api.js";
import { fakeServer, signIn } from "./test/server.js";

const LOGIN = "POST /api/v1/auth/login";
const STATE = "GET /api/v1/auth/login/state";
const CODE = "POST /api/v1/auth/login/code";
const CANCEL = "POST /api/v1/auth/login/cancel";
const START = "POST /api/v1/auth/totp/start";
const CONFIRM = "POST /api/v1/auth/totp/confirm";
const STEP = { next: "code", expires_at: "2026-10-10T20:05:00+00:00", email: "op@example.test" };
const PROFILE = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null,
                  signed_in_until: "2026-10-11T04:00:00+00:00" };
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/PhishAwareness:op%40example.test?secret=JBSWY3DPEHPK3PXP",
              qr: ["101", "010", "111"] };
const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

const signedOut = () => {
  const heard = vi.fn();
  window.addEventListener("phish-unauthorized", heard);
  return heard;
};

describe("the password step", () => {
  test("answers what comes next - nobody is signed in yet - and sends the form the backend expects", async () => {
    const server = fakeServer({ [LOGIN]: { body: STEP } });
    expect(await login("op@example.test", "a long passphrase here")).toEqual(STEP);
    const sent = server.sent(LOGIN)[0].form();
    expect(sent.get("username")).toBe("op@example.test");
    expect(sent.get("password")).toBe("a long passphrase here");
    expect(getSession()).toBeNull();
  });

  test("an account without an authenticator is sent to set one up", async () => {
    fakeServer({ [LOGIN]: { body: { ...STEP, next: "set_up" } } });
    expect((await login("op@example.test", "a long passphrase here")).next).toBe("set_up");
  });

  test.each([
    ["a profile, as the sign-in answered before two steps", PROFILE],
    ["a step this console does not know", { ...STEP, next: "fingerprint" }],
    ["nothing", null],
  ])("an answer that is not a step (%s) reads as a sentence - never as signed in", async (_name, body) => {
    fakeServer({ [LOGIN]: { body } });
    const err = await login("op@example.test", "a long passphrase here").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe(NOT_PROPER);
  });
});

describe("a refused code", () => {
  test("says what it is and how many tries are left - and signs nobody out", async () => {
    setSession(ANA);                                       // another tab's session in this browser
    const heard = signedOut();
    fakeServer({ [CODE]: { status: 401, body: {
      detail: "That code is not right. Type the code your authenticator app shows now.",
      code: "wrong_code", tries_left: 3 } } });
    const err = await sendCode("000000").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
    expect(err.message).toBe("That code is not right. Type the code your authenticator app shows now.");
    expect(err.code).toBe("wrong_code");
    expect(err.triesLeft).toBe(3);
    expect(err.until).toBeNull();
    expect(getSession()).toEqual(ANA);
    expect(heard).not.toHaveBeenCalled();
  });

  test("a locked account says until when codes are not checked", async () => {
    fakeServer({ [CODE]: { status: 429, headers: { "Retry-After": "840" }, body: {
      detail: "Too many wrong codes for this account - codes are not checked again for a while.",
      code: "locked", until: "2026-10-10T20:15:00+00:00" } } });
    const err = await sendCode("000000").catch((e) => e);
    expect(err.status).toBe(429);
    expect(err.code).toBe("locked");
    expect(err.until).toBe("2026-10-10T20:15:00+00:00");
    expect(err.triesLeft).toBeNull();
    expect(err.retryAfter).toBe(840);
  });

  test("a refusal without those parts has none (a rate limit, a proxy's page)", async () => {
    fakeServer({ [CODE]: { status: 429, body: { detail: "rate limit exceeded - try again shortly",
                                               code: 7, tries_left: "3", until: 12 } } });
    const err = await sendCode("000000").catch((e) => e);
    expect(err.message).toBe("rate limit exceeded - try again shortly");
    expect(err.code).toBeNull();
    expect(err.triesLeft).toBeNull();
    expect(err.until).toBeNull();
  });

  test("a sign-in that is over says start again - still nobody is signed out", async () => {
    setSession(ANA);
    const heard = signedOut();
    fakeServer({ [STATE]: { status: 401, body: {
      detail: "This sign-in has ended - sign in again with your password.", code: "start_again" } } });
    const err = await signInState().catch((e) => e);
    expect(err.code).toBe("start_again");
    expect(err.message).toBe("This sign-in has ended - sign in again with your password.");
    expect(getSession()).toEqual(ANA);
    expect(heard).not.toHaveBeenCalled();
  });
});

describe("the second step travels on the unfinished sign-in's own cookies", () => {
  const CALLS = [
    ["the code", () => sendCode("123456"), CODE, { body: PROFILE }],
    ["asking for the key", () => startTwoStep(), START, { body: KEY }],
    ["confirming the key", () => confirmTwoStep("123456"), CONFIRM, { body: { ...PROFILE, recovery_codes: ["A"] } }],
    ["giving the sign-in up", () => cancelSignIn(), CANCEL, { body: { status: "cancelled" } }],
  ];

  // One pending cookie pair per browser - but a page is in the middle of the ONE sign-in it began (the
  // password step) or took up (after a reload). Its value is what the page sends (review FX14).
  const BEGIN = [
    ["began with the password", () => login("op@example.test", "a long passphrase here")],
    ["took up after a reload", () => signInState()],
  ];
  const begun = { [LOGIN]: { body: STEP }, [STATE]: { body: STEP } };

  describe.each(BEGIN)("a sign-in this page %s", (_how, begin) => {
    test.each(CALLS)("%s sends that sign-in's CSRF value, never the session's", async (_name, call, route, answer) => {
      const server = fakeServer({ ...begun, [route]: answer });
      document.cookie = "pa_csrf=the-session-s; path=/";
      document.cookie = "pa_pending_csrf=the-sign-in-s; path=/";
      await begin();
      await call();
      expect(server.sent(route)[0].headers["X-CSRF-Token"]).toBe("the-sign-in-s");
    });

    test.each(CALLS)("%s still sends it when another tab's sign-in has taken the cookie", async (_name, call, route, answer) => {
      const server = fakeServer({ ...begun, [route]: answer });
      document.cookie = "pa_pending_csrf=the-sign-in-s; path=/";
      await begin();
      document.cookie = "pa_pending_csrf=another-tab-s; path=/";       // the browser's one pair is theirs now
      await call();
      expect(server.sent(route)[0].headers["X-CSRF-Token"]).toBe("the-sign-in-s");
    });
  });

  test("the sign-in a page began last is the one it is in", async () => {
    const server = fakeServer({ ...begun, [CODE]: { body: PROFILE } });
    document.cookie = "pa_pending_csrf=the-first-s; path=/";
    await login("op@example.test", "a long passphrase here");
    document.cookie = "pa_pending_csrf=the-second-s; path=/";
    await login("op@example.test", "a long passphrase here");
    await sendCode("123456");
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("the-second-s");
  });

  test("after a reload its proof is the cookie the question carried - not one set while it was answered (re-review RR3)",
    async () => {
      document.cookie = "pa_pending_csrf=proof-of-a; path=/";
      const server = fakeServer({
        [STATE]: () => {                                    // another tab's password step lands meanwhile
          document.cookie = "pa_pending_csrf=proof-of-b; path=/";
          return { body: STEP };
        },
        [CODE]: { status: 403, body: { detail: "Another sign-in.", code: "not_this_sign_in" } } });
      await signInState();
      await sendCode("123456").catch(() => {});
      expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("proof-of-a");   // refused: nothing counted on B
    });

  const refused = { status: 401, body: { detail: "This sign-in has ended.", code: "start_again" } };
  test.each([
    ["whose password was refused", () => login("op@example.test", "not the password"), LOGIN],
    ["that found no sign-in to take up", () => signInState(), STATE],
  ])("a page %s is in no sign-in: it sends no value, whatever cookie is there", async (_how, begin, route) => {
    const server = fakeServer({ ...begun, [CODE]: { body: PROFILE } });
    document.cookie = "pa_csrf=the-session-s; path=/";
    document.cookie = "pa_pending_csrf=an-earlier-s; path=/";
    await login("op@example.test", "a long passphrase here");          // in a sign-in ...
    server.on(route, refused);
    await begin().catch(() => {});                                     // ... and then in none
    document.cookie = "pa_pending_csrf=another-tab-s; path=/";
    await sendCode("123456");
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBeUndefined();
  });

  test("in production the __Host- cookie is the one sent", async () => {
    const server = fakeServer({ [STATE]: { body: STEP }, [CODE]: { body: PROFILE } });
    const jar = vi.spyOn(Document.prototype, "cookie", "get")
      .mockReturnValue("pa_pending_csrf=stale; __Host-pa_pending_csrf=prod-value; __Host-pa_csrf=the-session-s");
    try {
      await signInState();
    } finally {
      jar.mockRestore();
    }
    await sendCode("123456");
    expect(server.sent(CODE)[0].headers["X-CSRF-Token"]).toBe("prod-value");
  });

  test.each(CALLS)("%s goes whatever account this browser is signed in to", async (_name, call, route, answer) => {
    setSession(ANA);                                                  // this tab shows Ana ...
    localStorage.setItem("phish_session", JSON.stringify({ ...ANA, email: "bob@example.test" }));   // ... another tab: Bob
    const heard = signedOut();
    const server = fakeServer({ [route]: answer });
    await call();
    expect(server.sent(route)).toHaveLength(1);
    expect(heard).not.toHaveBeenCalled();
  });

  test("what the page asks after a reload is a plain question: no CSRF value, the step as the answer", async () => {
    const server = fakeServer({ [STATE]: { body: { ...STEP, next: "set_up" } } });
    document.cookie = "pa_pending_csrf=the-sign-in-s; path=/";
    expect(await signInState()).toEqual({ ...STEP, next: "set_up" });
    expect(server.sent(STATE)[0].headers["X-CSRF-Token"]).toBeUndefined();
  });

  test("an answer to it that is not a step reads as a sentence", async () => {
    fakeServer({ [STATE]: { body: { status: "ok" } } });
    expect((await signInState().catch((e) => e)).message).toBe(NOT_PROPER);
  });

  test.each([
    ["without an address", { next: "code", expires_at: STEP.expires_at }],
    ["with an empty address", { ...STEP, email: "" }],
    ["with an address that is no text", { ...STEP, email: ["op@example.test"] }],
  ])("a step %s reads as a sentence - never \"Signing in as undefined\" (review FX10)", async (_n, body) => {
    fakeServer({ [STATE]: { body } });
    expect((await signInState().catch((e) => e)).message).toBe(NOT_PROPER);
  });

  test("a browser knows whether it is in the middle of a sign-in by that sign-in's CSRF cookie", () => {
    expect(hasUnfinishedSignIn()).toBe(false);
    document.cookie = "pa_csrf=the-session-s; path=/";
    expect(hasUnfinishedSignIn()).toBe(false);
    document.cookie = "pa_pending_csrf=the-sign-in-s; path=/";
    expect(hasUnfinishedSignIn()).toBe(true);
  });

  test("in production it is the __Host- cookie", () => {
    const jar = vi.spyOn(Document.prototype, "cookie", "get").mockReturnValue("__Host-pa_pending_csrf=prod-value");
    try {
      expect(hasUnfinishedSignIn()).toBe(true);
    } finally {
      jar.mockRestore();
    }
  });
});

describe("what the second step answers", () => {
  test("a right code: the profile to keep, apart from what is only to be said once", async () => {
    const server = fakeServer({ [CODE]: { body: { ...PROFILE, recovery_codes_left: null } } });
    expect(await sendCode(" 123 456 ")).toEqual({ profile: PROFILE, recoveryCodesLeft: null });
    expect(server.sent(CODE)[0].json()).toEqual({ code: " 123 456 " });      // the server reads spaces itself
  });

  test("a recovery code: how many are left comes with it", async () => {
    fakeServer({ [CODE]: { body: { ...PROFILE, recovery_codes_left: 7 } } });
    expect(await sendCode("ABCD-EFGH-JKLM-NPQR")).toEqual({ profile: PROFILE, recoveryCodesLeft: 7 });
  });

  test("the key to add to the authenticator app, as the server gave it", async () => {
    const server = fakeServer({ [START]: { body: KEY } });
    expect(await startTwoStep()).toEqual(KEY);
    expect(server.sent(START)[0].method).toBe("POST");
  });

  test("the key confirmed: the profile, and the recovery codes apart from it", async () => {
    const codes = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
    const server = fakeServer({ [CONFIRM]: { body: { ...PROFILE, recovery_codes: codes } } });
    expect(await confirmTwoStep("123456")).toEqual({ profile: PROFILE, recoveryCodes: codes });
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "123456" });
  });

  test.each([
    ["a code answered without an account", () => sendCode("123456"), CODE, { status: "ok" }],
    ["a code answered without a role", () => sendCode("123456"), CODE, { email: "op@example.test" }],
    ["a code answered without an address", () => sendCode("123456"), CODE, { role: "operator" }],
    ["a code answered with nothing", () => sendCode("123456"), CODE, null],
    ["a key that is not one", () => startTwoStep(), START, { secret: "JBSW", qr: "1010" }],
    ["a key without its text", () => startTwoStep(), START, { qr: ["1"] }],
    ["a key whose rows are not text", () => startTwoStep(), START, { secret: "JBSW", qr: [1, 0] }],
    ["a confirmation without recovery codes", () => confirmTwoStep("123456"), CONFIRM, PROFILE],
    ["a confirmation without an account", () => confirmTwoStep("123456"), CONFIRM, { recovery_codes: ["A"] }],
  ])("%s reads as a sentence, not as signed in", async (_name, call, route, body) => {
    fakeServer({ [route]: { body } });
    const err = await call().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe(NOT_PROPER);
  });
});

describe("giving a sign-in up", () => {
  test.each([
    ["no connection", () => { throw new TypeError("Failed to fetch"); }],
    ["a refusal", { status: 500, body: { detail: "boom" } }],
    ["a busy server", { status: 503, body: { detail: "busy" }, headers: { "Retry-After": "5" } }],
  ])("never throws and asks once (%s): the sign-in ends by itself in minutes", async (_name, answer) => {
    const server = fakeServer({ [CANCEL]: answer });
    await expect(cancelSignIn()).resolves.toBeUndefined();
    expect(server.sent(CANCEL)).toHaveLength(1);
  });

  test("gives up waiting for a server that does not answer", async () => {
    vi.useFakeTimers();
    try {
      let stopped = false;
      vi.stubGlobal("fetch", vi.fn((_url, opts) => new Promise((_resolve, reject) => {
        opts.signal.addEventListener("abort", () => { stopped = true; reject(new DOMException("aborted", "AbortError")); });
      })));
      const done = cancelSignIn();
      await vi.advanceTimersByTimeAsync(7900);
      expect(stopped).toBe(false);
      await vi.advanceTimersByTimeAsync(200);
      await expect(done).resolves.toBeUndefined();
      expect(stopped).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("a signed-in person's own two-step sign-in, and an administrator's reset", () => {
  const STATE = "GET /api/v1/auth/two-step";
  const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
  const RSTART = "POST /api/v1/auth/two-step/replace/start";
  const RCONFIRM = "POST /api/v1/auth/two-step/replace/confirm";
  const RESET = "POST /api/v1/tenants/t1/manage/users/u3/reset-two-step";
  const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"];
  const CALLS = [
    ["how many recovery codes are left", () => getTwoStep(), STATE, undefined, { recovery_codes_left: 7 }, 7],
    ["new recovery codes", () => renewRecoveryCodes("123456"), RENEW, { code: "123456" }, { recovery_codes: CODES }, CODES],
    ["the new app's key", () => replaceStart("ABCD-EFGH-JKLM-NPQR"), RSTART, { code: "ABCD-EFGH-JKLM-NPQR" }, KEY, KEY],
    ["the new app confirmed", () => replaceConfirm("654321"), RCONFIRM, { code: "654321" }, { recovery_codes: CODES }, CODES],
    ["an administrator's reset", () => resetTwoStep("t1", "u3", "123456"), RESET, { code: "123456" }, { reset: "u3" }, { reset: "u3" }],
  ];

  test.each(CALLS)("%s: sends what the backend expects, as the session's own request", async (_n, call, route, body, answer, got) => {
    signIn({});
    const server = fakeServer({ [route]: { body: answer } });
    document.cookie = "pa_csrf=the-session-s; path=/";
    document.cookie = "pa_pending_csrf=a-sign-in-s; path=/";
    expect(await call()).toEqual(got);
    const [sent] = server.sent(route);
    if (body === undefined) {
      expect(sent.body).toBeUndefined();
      expect(sent.headers["X-CSRF-Token"]).toBeUndefined();        // a plain question
    } else {
      expect(sent.json()).toEqual(body);
      expect(sent.headers["X-CSRF-Token"]).toBe("the-session-s");  // never an unfinished sign-in's value
    }
  });

  test.each(CALLS)("%s: nothing goes once this browser answers for another account", async (_n, call, route, _b, answer) => {
    setSession(ANA);                                                  // this tab shows Ana ...
    localStorage.setItem("phish_session", JSON.stringify({ ...ANA, email: "bob@example.test" }));   // ... another tab: Bob
    const server = fakeServer({ [route]: { body: answer } });
    const err = await call().catch((e) => e);
    expect(err.status).toBe(401);
    expect(server.sent(route)).toHaveLength(0);
  });

  test.each([
    ["a count that is no number", () => getTwoStep(), STATE, { recovery_codes_left: "7" }],
    ["a count that is missing", () => getTwoStep(), STATE, { status: "ok" }],
    ["a count answered with nothing", () => getTwoStep(), STATE, null],
    ["a new key without its rows", () => replaceStart("123456"), RSTART, { secret: "JBSW" }],
    ["a new key without its text", () => replaceStart("123456"), RSTART, { qr: ["1"] }],
    ["a confirmation without codes", () => replaceConfirm("123456"), RCONFIRM, {}],
    // review FX10: what the screens draw must be what they can draw
    ["a new key without rows to draw", () => replaceStart("123456"), RSTART, { secret: "JBSW", qr: [] }],
    ["a new key with empty text", () => replaceStart("123456"), RSTART, { secret: "", qr: ["1"] }],
  ])("%s reads as a sentence", async (_name, call, route, body) => {
    signIn({});
    fakeServer({ [route]: { body } });
    const err = await call().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe(NOT_PROPER);
  });

  // CHANGED ON PURPOSE (N1565, chat 58): new recovery codes whose answer is of another shape were made all the same -
  // the server replaced the codes before it answered: said as made (C-4's UNREAD_CHANGE), never "try again" as a read
  test.each([
    ["new codes that are no list", { recovery_codes: "AAAA" }],
    ["new codes that are missing", {}],
    ["new codes that are not text", { recovery_codes: [{}] }],
    ["new codes, one of them empty", { recovery_codes: ["AAAA", ""] }],
    ["no new codes at all", { recovery_codes: [] }],
  ])("%s: said as made - the codes you had no longer work", async (_name, body) => {
    signIn({});
    fakeServer({ [RENEW]: { body } });
    const err = await renewRecoveryCodes("123456").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("unread_change");
    expect(err.message).toBe("New recovery codes were made, but the server's answer could not be read, so they cannot "
      + "be shown - the codes you had no longer work. Make new recovery codes again to get codes you can save.");
  });

  test("giving the new app up tells the server as the session's own request - and never throws", async () => {
    const RCANCEL = "POST /api/v1/auth/two-step/replace/cancel";
    signIn({});
    const server = fakeServer({ [RCANCEL]: { body: { status: "cancelled" } } });
    document.cookie = "pa_csrf=the-session-s; path=/";
    expect(await replaceCancel()).toBeUndefined();
    expect(server.sent(RCANCEL)[0].headers["X-CSRF-Token"]).toBe("the-session-s");
    server.on(RCANCEL, { status: 503, body: { detail: "Busy." } });
    expect(await replaceCancel()).toBeUndefined();              // not heard: the key goes by itself
    expect(server.sent(RCANCEL)).toHaveLength(2);
  });

  test("a wrong code there is a refusal that says what it is - the session stays", async () => {
    signIn(ANA);
    const heard = signedOut();
    fakeServer({ [RESET]: { status: 403, body: {
      detail: "That code is not right. Type the code your authenticator app shows now.", code: "wrong_code" } } });
    const err = await resetTwoStep("t1", "u3", "000000").catch((e) => e);
    expect(err.status).toBe(403);
    expect(err.code).toBe("wrong_code");
    expect(err.triesLeft).toBeNull();
    expect(getSession()).toMatchObject({ email: ANA.email });
    expect(heard).not.toHaveBeenCalled();
  });

  test("a 401 there is what it is everywhere: the session has ended", async () => {
    signIn(ANA);
    const heard = signedOut();
    fakeServer({ [RENEW]: { status: 401, body: {
      detail: "You were signed out after 30 minutes without activity. Sign in again.", code: "idle" } } });
    const err = await renewRecoveryCodes("123456").catch((e) => e);
    expect(err.status).toBe(401);
    expect(getSession()).toBeNull();
    expect(heard).toHaveBeenCalledTimes(1);
  });
});
