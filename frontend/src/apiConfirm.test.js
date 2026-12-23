// The code again on a network the sign-in has not used (Phase 7a, N19): the
// backend pauses such a request - a 401 `confirm_again`, which is NOT an end -
// until the owner's code comes. api.js asks once for every request paused
// meanwhile ("phish-confirm-again"), confirmNetwork() sends the code, and each
// paused request is sent again; a session that ends meanwhile settles them all.
import { afterEach, describe, expect, test, vi } from "vitest";
import { ApiError, confirmNetwork, createOrganisation, forgotPassword, getCampaigns, getSession, getSummary, inviteUser,
         logout, makeServiceToken, renewRecoveryCodes, replaceCancel, replaceConfirm, replaceStart, resetTwoStep, rotateSecret,
         setSession, updateUser } from "./api.js";
import { authenticator, deferred, fakeServer } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
// a summary as the overview reads one (its reads are checked - K2): sent here as any read that goes through
const SCORED = { scored: 3, campaigns: 0, mean_hrs: 0, max_hrs: 0, mean_susceptibility: 0,
                 employees_with_breached_submission: 0 };
// ... and a campaign as it reads one
const CAMPAIGN = { campaign_id: "c1", name: "c1", tier: 1, vector: "link_only", targets: 0, mean_depth: 0,
                   opened: 0, clicked: 0, submitted: 0, reported: 0, seen: 0, department: null };
const CAMPAIGNS = "GET /api/v1/tenants/t1/dashboard/campaigns";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const PAUSED = { status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } };
const WRONG_SAID = "That code is not right. Type the code your authenticator app shows now.";
const WRONG = { status: 403, body: { detail: WRONG_SAID, code: "wrong_code" } };
const ENDED_SAID = "You were signed out because wrong codes were typed for this sign-in from a network it had not "
  + "used. If that wasn't you, sign in again and " + "go to Security. In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.";
const OK = { body: { status: "ok" } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

let listening = [];
function heard(name) {
  const fn = vi.fn();
  window.addEventListener(name, fn);
  listening.push([name, fn]);
  return fn;
}
afterEach(() => {
  listening.forEach(([name, fn]) => window.removeEventListener(name, fn));
  listening = [];
});

// Has the promise settled (either way) by the time pending work has run?
async function settled(promise) {
  let done = false;
  promise.then(() => { done = true; }, () => { done = true; });
  await new Promise((resolve) => setTimeout(resolve, 20));
  return done;
}

describe("a request from a network the sign-in has not used", () => {
  test("waits for the code - nobody is signed out - and the question is asked once, in the server's words",
    async () => {
      setSession(ANA);
      const ended = heard("phish-unauthorized");
      const asked = heard("phish-confirm-again");
      fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }] });
      const answer = getSummary("t1");
      await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
      expect(asked.mock.calls[0][0].detail).toEqual({ sentence: PAUSED_SAID, id: expect.any(Number) });
      expect(await settled(answer)).toBe(false);
      expect(ended).not.toHaveBeenCalled();
      expect(getSession()).toEqual(ANA);
    });

  test("the right code sends it on: the paused request is asked again and its answer comes back", async () => {
    setSession(ANA);
    document.cookie = "pa_csrf=the-session-proof; path=/";
    heard("phish-confirm-again");
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [CONFIRM]: OK });
    const answer = getSummary("t1");
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await confirmNetwork("123456");
    expect(await answer).toEqual(SCORED);
    expect(server.sent(SUMMARY)).toHaveLength(2);
    const sent = server.sent(CONFIRM);
    expect(sent).toHaveLength(1);
    expect(sent[0].json()).toEqual({ code: "123456" });
    expect(sent[0].headers["X-CSRF-Token"]).toBe("the-session-proof");
  });

  test("requests paused together hear ONE question, and one code sends them all on", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [CAMPAIGNS]: [PAUSED, { body: [CAMPAIGN] }],
      [CONFIRM]: OK,
    });
    const both = Promise.all([getSummary("t1"), getCampaigns("t1")]);
    await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await settled(both);
    expect(asked).toHaveBeenCalledTimes(1);
    await confirmNetwork("123456");
    expect(await both).toEqual([SCORED, [CAMPAIGN]]);
    expect(server.sent(CONFIRM)).toHaveLength(1);
  });

  test("a wrong code is refused in the server's words and the requests keep waiting for the next one", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [CONFIRM]: [WRONG, OK] });
    const answer = getSummary("t1");
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    const err = await confirmNetwork("000000").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect([err.status, err.code, err.message]).toEqual([403, "wrong_code", WRONG_SAID]);
    expect(await settled(answer)).toBe(false);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(getSession()).toEqual(ANA);
    await confirmNetwork("123456");
    expect(await answer).toEqual(SCORED);
  });

  test("the 5th wrong code ends the sign-in: the console is signed out saying why, and the paused requests end "
       + "with it - never asked again", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const ended = heard("phish-unauthorized");
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [CONFIRM]: { status: 401, body: { detail: ENDED_SAID, code: "network_code_failed" } },
    });
    const answer = getSummary("t1");
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    const err = await confirmNetwork("000000").catch((e) => e);
    expect(err.status).toBe(401);
    expect(ended).toHaveBeenCalledTimes(1);
    expect(ended.mock.calls[0][0].detail).toEqual({ code: "network_code_failed", detail: ENDED_SAID, where: null });
    const late = await answer.catch((e) => e);
    expect(late).toBeInstanceOf(ApiError);
    expect(late.status).toBe(401);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(getSession()).toBeNull();
  });

  test("signing out settles the paused requests - nothing is asked again; a later pause is a new question",
    async () => {
      setSession(ANA);
      const asked = heard("phish-confirm-again");
      const server = fakeServer({ [SUMMARY]: PAUSED, [LOGOUT]: { status: 204 }, [CONFIRM]: OK });
      const answer = getSummary("t1");
      await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
      expect(await logout()).toBe("signed_out");
      const late = await answer.catch((e) => e);
      expect(late).toBeInstanceOf(ApiError);
      expect(late.status).toBe(401);
      expect(server.sent(SUMMARY)).toHaveLength(1);
      // the next account's paused request asks again - the old question is over
      setSession(ANA);
      const next = getSummary("t1");
      await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(2));
      expect(await settled(next)).toBe(false);
    });

  test("after the code, a later pause is a new question - it waits for its own code", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }, PAUSED, { body: { ...SCORED, scored: 4 } }],
      [CONFIRM]: OK,
    });
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    await confirmNetwork("123456");
    expect(await first).toEqual(SCORED);
    const second = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(2));
    expect(await settled(second)).toBe(false);
    expect(server.sent(SUMMARY)).toHaveLength(3);
    await confirmNetwork("654321");
    expect(await second).toEqual({ ...SCORED, scored: 4 });
  });

  test("a pause heard after the account has left asks nothing - the next account is never asked for a code",
    async () => {
      setSession(ANA);
      const asked = heard("phish-confirm-again");
      const held = deferred();
      fakeServer({ [SUMMARY]: () => held.promise.then(() => PAUSED) });
      const answer = getSummary("t1");
      setSession({ ...ANA, email: "bo@example.test" });         // another account signed in meanwhile
      held.resolve();
      const err = await answer.catch((e) => e);
      expect(err).toBeInstanceOf(ApiError);
      expect(err.code).toBe("confirm_again");
      expect(asked).not.toHaveBeenCalled();
      expect(getSession().email).toBe("bo@example.test");
    });

  test("a pause without the server's sentence is asked in the console's own copy of it", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    fakeServer({ [SUMMARY]: { status: 401, body: { code: "confirm_again" } } });
    const answer = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    expect(asked.mock.calls[0][0].detail).toEqual({ sentence: PAUSED_SAID, id: expect.any(Number) });
    await settled(answer);
  });

  test("a code typed when no request waits sends nothing on, and does no harm", async () => {
    setSession(ANA);
    const server = fakeServer({ [CONFIRM]: OK });
    await confirmNetwork("123456");
    expect(server.sent(CONFIRM)).toHaveLength(1);
    expect(getSession()).toEqual(ANA);
  });

  test("the code's own request is never paused - it is the answer: a pause for it reads as signed out", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const ended = heard("phish-unauthorized");
    fakeServer({ [CONFIRM]: PAUSED });
    const err = await confirmNetwork("123456").catch((e) => e);
    expect(err.status).toBe(401);
    expect(asked).not.toHaveBeenCalled();
    expect(ended.mock.calls[0][0].detail.code).toBe("signed_out");
  });

  test("a call whose proof is not the session (an emailed link, 'Forgot password?') is never paused", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    fakeServer({ "POST /api/v1/account/forgot": PAUSED });
    const err = await forgotPassword("ana@example.test").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
    expect(asked).not.toHaveBeenCalled();
    expect(getSession()).toEqual(ANA);
  });
});

// A step-up carries a code of two-step sign-in (Phase 7a, N125). The code that
// answers the pause uses its time step - and the backend never takes an
// earlier or the same step after it (mfa.py _use_step) - so the step-up sent
// again with the code typed before the pause would be refused as a wrong code
// and counted on the account's lock. It is not sent again: it fails in the
// console's words, for the next code. (authenticator(): a code IS its step.)
const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
  + "shows.";
const RESET = "POST /api/v1/tenants/t1/manage/users/u2/reset-two-step";
const NEW_CODES = { body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } };
const KEY = { body: { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101"] } };

describe("a request that carries a two-step code is not sent again after the pause (N125)", () => {
  test.each([
    ["new recovery codes", () => renewRecoveryCodes("100"), "POST /api/v1/auth/two-step/recovery-codes", NEW_CODES,
     true],
    ["another app: the current app's code", () => replaceStart("100"), "POST /api/v1/auth/two-step/replace/start",
     KEY, true],
    ["an administrator's reset of someone's two-step sign-in", () => resetTwoStep("t1", "u2", "100"), RESET,
     { status: 204 }, true],
    // the user's word at the gate, 23 December 2026: these need the administrator's own code too
    ["an invitation", () => inviteUser("t1", { email: "op2@example.test", role: "operator" }, "100"),
     "POST /api/v1/tenants/t1/manage/users", { status: 201 }, true],
    ["a new organisation", () => createOrganisation("Northwind", "boss@example.test", "100"),
     "POST /api/v1/organisations", { status: 201 }, true],
    ["a new service token", () => makeServiceToken("t1", { name: "Job", scopes: ["events:write"] }, "100"),
     "POST /api/v1/tenants/t1/manage/service-tokens", { status: 201 }, true],
    ["a new secret", () => rotateSecret("t1", "webhook_secret", "100"),
     "POST /api/v1/tenants/t1/manage/integration/rotate", { body: { value: "whsec-1" } }, true],
    ["a higher role", () => updateUser("t1", "u2", { role: "operator", department_scope: "" }, "100"),
     "PATCH /api/v1/tenants/t1/manage/users/u2", { body: {} }, true],
    // the new app's code is checked against its waiting key, with no step rule
    // - but by now it may be past its time (a miss on the key's tries): no
    // code typed before the pause is sent after it
    ["another app: the NEW app's code", () => replaceConfirm("100"), "POST /api/v1/auth/two-step/replace/confirm",
     NEW_CODES, false],
  ])("%s", async (_, send, key, done, stepRule) => {
    setSession(ANA);
    heard("phish-confirm-again");
    const app = authenticator();
    const server = fakeServer({
      [key]: [PAUSED, (r) => (!stepRule || app.take(r.json().code) ? done : WRONG)],
      [CONFIRM]: (r) => (app.take(r.json().code) ? OK : WRONG),
    });
    const answer = send().catch((e) => e);
    await vi.waitFor(() => expect(server.sent(key)).toHaveLength(1));
    await confirmNetwork("100");                    // the code still on screen: right for the network
    const err = await answer;
    expect(err).toBeInstanceOf(ApiError);
    expect([err.code, err.message]).toEqual(["not_resent", CODE_FIRST]);
    expect(server.sent(key)).toHaveLength(1);       // not sent again
    expect(app.misses).toBe(0);                     // no wrong code counted on the account
    expect(getSession()).toEqual(ANA);              // nobody is signed out
  });

  test("asked again after a busy answer, it still is not sent again after a pause", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const app = authenticator();
    const busy = { status: 503, headers: { "Retry-After": "0" }, body: { detail: "Busy - try again in a moment." } };
    const server = fakeServer({
      [RESET]: [busy, PAUSED, (r) => (app.take(r.json().code) ? { status: 204 } : WRONG)],
      [CONFIRM]: (r) => (app.take(r.json().code) ? OK : WRONG),
    });
    const answer = resetTwoStep("t1", "u2", "100").catch((e) => e);
    await vi.waitFor(() => expect(server.sent(RESET)).toHaveLength(2));
    await confirmNetwork("100");
    expect((await answer).code).toBe("not_resent");
    expect(server.sent(RESET)).toHaveLength(2);
    expect(app.misses).toBe(0);
  });

  test("a paused request that carries no code still goes again - once - after the code", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const cancel = "POST /api/v1/auth/two-step/replace/cancel";
    const server = fakeServer({ [cancel]: [PAUSED, { status: 204 }], [CONFIRM]: OK });
    const done = replaceCancel();
    await vi.waitFor(() => expect(server.sent(cancel)).toHaveLength(1));
    await confirmNetwork("100");
    await done;
    expect(server.sent(cancel)).toHaveLength(2);
  });
});

describe("the end reasons of Phase 7a sign the console out in the server's words", () => {
  test.each(["different_browser", "reported", "ended_by_owner", "network_code_failed"])("%s", async (code) => {
    setSession(ANA);
    const ended = heard("phish-unauthorized");
    fakeServer({ [SUMMARY]: { status: 401, body: { detail: `Said for ${code}.`, code } } });
    expect((await getSummary("t1").catch((e) => e)).status).toBe(401);
    expect(ended.mock.calls[0][0].detail).toEqual({ code, detail: `Said for ${code}.`, where: null });
    expect(getSession()).toBeNull();
  });
});

// A question already answered (review R2 (c), FX16): a request sent BEFORE the
// last confirm whose confirm_again comes after it is covered by that confirm -
// it goes again once, without asking; one sent after it still asks. And a
// second tab of the same account: when this tab is shown again while its
// question waits, ONE paused request is asked again - a 200 means the other
// tab answered the code, and the pause ends here too.
describe("a question another confirm has answered (FX16)", () => {
  const CHECKED = [CAMPAIGN];
  function shownAgain(state = "visible") {
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    document.dispatchEvent(new Event("visibilitychange"));
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
  }

  test("a request sent before the last confirm, paused after it, goes again once - nothing is asked", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const late = deferred();
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [CAMPAIGNS]: [() => late.promise, { body: CHECKED }],
      [CONFIRM]: OK,
    });
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    const second = getCampaigns("t1");                 // on its way before the confirm
    await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
    await confirmNetwork("123456");
    expect(await first).toEqual(SCORED);
    late.resolve(PAUSED);                              // its pause is heard after the confirm
    expect(await settled(second)).toBe(true);
    expect(await second).toEqual(CHECKED);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(server.sent(CAMPAIGNS)).toHaveLength(2);
  });

  test("sent again once only: paused once more, it asks", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const late = deferred();
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [CAMPAIGNS]: [() => late.promise, PAUSED, { body: CHECKED }],
      [CONFIRM]: OK,
    });
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    const second = getCampaigns("t1");
    await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
    await confirmNetwork("123456");
    await first;
    late.resolve(PAUSED);
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(2));
    expect(await settled(second)).toBe(false);
    await confirmNetwork("654321");
    expect(await second).toEqual(CHECKED);
    expect(server.sent(CAMPAIGNS)).toHaveLength(3);
  });

  test("a request sent after the last confirm still asks", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [CAMPAIGNS]: [PAUSED, { body: CHECKED }],
      [CONFIRM]: OK,
    });
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    await confirmNetwork("123456");
    await first;
    const second = getCampaigns("t1");                 // sent after the confirm
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(2));
    expect(await settled(second)).toBe(false);
    expect(server.sent(CAMPAIGNS)).toHaveLength(1);
    await confirmNetwork("654321");
    expect(await second).toEqual(CHECKED);
  });

  test("a step-up sent before the last confirm is not sent again either (N125) - and nothing is asked", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const late = deferred();
    const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { body: SCORED }],
      [RENEW]: [() => late.promise, NEW_CODES],
      [CONFIRM]: OK,
    });
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    const renew = renewRecoveryCodes("100").catch((e) => e);
    await vi.waitFor(() => expect(server.sent(RENEW)).toHaveLength(1));
    await confirmNetwork("123456");
    await first;
    late.resolve(PAUSED);
    expect(await settled(renew)).toBe(true);
    expect((await renew).code).toBe("not_resent");
    expect(server.sent(RENEW)).toHaveLength(1);
    expect(asked).toHaveBeenCalledTimes(1);
  });

  test("the tab shown again: ONE paused request is asked again - its 200 ends the pause (another tab answered)",
    async () => {
      setSession(ANA);
      const asked = heard("phish-confirm-again");
      const over = heard("phish-confirm-over");
      const server = fakeServer({
        [SUMMARY]: [PAUSED, { body: SCORED }],
        [CAMPAIGNS]: [PAUSED, { body: CHECKED }],
      });
      const both = Promise.all([getSummary("t1"), getCampaigns("t1")]);
      await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
      await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
      shownAgain();
      expect(await settled(both)).toBe(true);
      expect(await both).toEqual([SCORED, CHECKED]);
      expect(server.sent(SUMMARY)).toHaveLength(2);      // its answer is the paused request's own
      expect(server.sent(CAMPAIGNS)).toHaveLength(2);
      expect(server.sent(CONFIRM)).toHaveLength(0);
      expect(over).toHaveBeenCalledTimes(1);
    });

  // FX38: the read asked again is taken once, before it goes - another read
  // paused while it is on its way is not handed its answer.
  test("a read paused while the asked-again one is on its way gets its OWN answer, never that one's (FX38)",
    async () => {
      setSession(ANA);
      const asked = heard("phish-confirm-again");
      const over = heard("phish-confirm-over");
      const probe = deferred();
      const server = fakeServer({
        [SUMMARY]: [PAUSED, () => probe.promise],
        [CAMPAIGNS]: [PAUSED, { body: CHECKED }],
      });
      const first = getSummary("t1");
      await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
      shownAgain();                                      // the summary is asked again...
      await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(2));
      const second = getCampaigns("t1");                 // ...and meanwhile the campaigns come back paused
      await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
      await settled(second);
      probe.resolve({ body: SCORED });            // the other tab had answered: a 200
      expect(await settled(Promise.all([first, second]))).toBe(true);
      expect(await first).toEqual(SCORED);
      expect(await second).toEqual(CHECKED);             // its own answer - sent again for it
      expect(server.sent(SUMMARY)).toHaveLength(2);
      expect(server.sent(CAMPAIGNS)).toHaveLength(2);
      expect(server.sent(CONFIRM)).toHaveLength(0);
      expect(asked).toHaveBeenCalledTimes(1);
      expect(over).toHaveBeenCalledTimes(1);
    });

  test("... still paused there: the question stays, and only one request was asked again", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const over = heard("phish-confirm-over");
    let confirmed = false;                             // paused until the code comes here
    const server = fakeServer({
      [SUMMARY]: () => (confirmed ? { body: SCORED } : PAUSED),
      [CAMPAIGNS]: () => (confirmed ? { body: CHECKED } : PAUSED),
      [CONFIRM]: () => { confirmed = true; return OK; },
    });
    const both = Promise.all([getSummary("t1"), getCampaigns("t1")]);
    await vi.waitFor(() => expect(server.sent(CAMPAIGNS)).toHaveLength(1));
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    await settled(both);
    shownAgain();
    shownAgain();                                      // shown twice in a row: still one request
    expect(await settled(both)).toBe(false);
    expect(server.sent(SUMMARY).length + server.sent(CAMPAIGNS).length).toBe(3);
    expect(asked).toHaveBeenCalledTimes(1);
    expect(over).not.toHaveBeenCalled();
    await confirmNetwork("123456");
    expect(await both).toEqual([SCORED, CHECKED]);
  });

  test("a paused write is never the one asked again: with only a write waiting, showing the tab sends nothing",
    async () => {
      setSession(ANA);
      heard("phish-confirm-again");
      const cancel = "POST /api/v1/auth/two-step/replace/cancel";
      const server = fakeServer({ [cancel]: [PAUSED, { status: 204 }], [CONFIRM]: OK });
      const done = replaceCancel();
      await vi.waitFor(() => expect(server.sent(cancel)).toHaveLength(1));
      await settled(done);
      shownAgain();
      expect(await settled(done)).toBe(false);
      expect(server.sent(cancel)).toHaveLength(1);
      await confirmNetwork("123456");
      await done;
      expect(server.sent(cancel)).toHaveLength(2);
    });

  test("the read asked again finds the session ended: signed out, saying why", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const ended = heard("phish-unauthorized");
    const server = fakeServer({
      [SUMMARY]: [PAUSED, { status: 401, body: { detail: "Ended for idling.", code: "idle" } }],
    });
    const first = getSummary("t1").catch((e) => e);
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await settled(first);
    shownAgain();
    await vi.waitFor(() => expect(ended).toHaveBeenCalledTimes(1));
    expect(ended.mock.calls[0][0].detail.code).toBe("idle");
    expect(getSession()).toBeNull();
    expect((await first).status).toBe(401);
  });

  test("hidden, or with nothing paused, showing the tab asks nothing", async () => {
    setSession(ANA);
    const asked = heard("phish-confirm-again");
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [CONFIRM]: OK });
    shownAgain();
    expect(server.requests).toHaveLength(0);
    const first = getSummary("t1");
    await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
    await settled(first);
    shownAgain("hidden");
    expect(await settled(first)).toBe(false);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    await confirmNetwork("123456");
    expect(await first).toEqual(SCORED);
  });

  // RF1: the read asked again goes under the same check as every request - a
  // tab whose account it no longer is sends nothing, and its paused read is
  // never handed the other account's answer.
  const BOB = { role: "org_admin", tenant_id: "t1", email: "bob@example.test", department_scope: null };
  test("another account signed in at this browser meanwhile: showing the tab sends nothing (RF1)", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const ended = heard("phish-unauthorized");
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: { scored: 99 } }] });   // Bob's answer
    const first = getSummary("t1").catch((e) => e);
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await settled(first);
    localStorage.setItem("phish_session", JSON.stringify(BOB));     // Bob signed in, in another tab
    shownAgain();
    expect(await settled(first)).toBe(true);
    const got = await first;
    expect(got).toBeInstanceOf(ApiError);
    expect(got.status).toBe(401);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(ended.mock.calls.map((c) => c[0].detail.code)).toEqual(["other_account"]);
    expect(getSession().email).toBe(BOB.email);                     // the other tab's sign-in stays
  });

  test("this account signed out at this browser meanwhile: showing the tab sends nothing (RF1)", async () => {
    setSession(ANA);
    heard("phish-confirm-again");
    const ended = heard("phish-unauthorized");
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: { scored: 99 } }] });
    const first = getSummary("t1").catch((e) => e);
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await settled(first);
    localStorage.removeItem("phish_session");                       // signed out in another tab
    shownAgain();
    expect(await settled(first)).toBe(true);
    const got = await first;
    expect(got).toBeInstanceOf(ApiError);
    expect(got.status).toBe(401);
    expect(server.sent(SUMMARY)).toHaveLength(1);
    expect(ended.mock.calls.map((c) => c[0].detail.code)).toEqual(["signed_out"]);
  });
});
