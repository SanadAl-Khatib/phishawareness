// Phase 9c, K8-a (K8 - PLAN_PHASE9C_BUILD.md 5.7; BD-03, TR-12): the AI provider's calls, in aiApi.js - area K's own
// module (2.3: api.js is S4's). Each answer is held to the shape the backend gives (backend/app/api/ai_schemas.py,
// routes_ai_provider.py - 5.3's status, 5.6's Test and sample with K-g's `label`, N3376): every answer the backend
// gives passes, another shape is a failed read - or, for a change, the change's own "made, its answer unread"
// (UNREAD_CHANGE: the server made it before it answered). Every request that carries an authenticator code - a save
// with a new key or a change of the organisations allowed, the key's removal (N3105) - is marked `oneTimeCode`: after
// the code to go on (a network the sign-in has not used) it is never sent again (TR-12, N125); a save of the model or
// the caps alone carries none and is sent again as any request. Only fetch is replaced.
import { describe, expect, test, vi } from "vitest";
import { NOT_RESENT, UNREAD_CHANGE, confirmNetwork, pendingQuestion } from "./api.js";
import {
  REMOVE_UNREAD, SAMPLE_UNREAD, SAVE_UNREAD, TEST_UNREAD, getAIProvider, isSimulated, removeAIKey, sampleDraft,
  saveAIProvider, testAIKey,
} from "./aiApi.js";
import {
  DRAFT, FRESH, GET, PUT, REMOVE, ROOT, SAMPLE, SAMPLED, SIMULATED_SAMPLE, STATUS, TEST,
} from "./test/aiProvider.js";
import { fakeServer, signIn } from "./test/server.js";

const CONFIRM = "POST /api/v1/auth/session/confirm";
const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                      code: "confirm_again" } };
const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app shows.";

function signedIn(routes) {
  signIn(ROOT);
  document.cookie = "pa_csrf=csrf-1; path=/";
  return fakeServer(routes);
}
const FORM = { model: "claude-sonnet-5-5", per_run_cap: 5, daily_draft_cap: 20, daily_cost_cap_cents: 250,
               tenant_ids: ["t1"] };

describe("the status (GET /api/v1/ai-provider, AIProviderOut)", () => {
  test("a leap day is a real day", async () => {
    signedIn({ [GET]: { body: { ...STATUS, today: { ...STATUS.today, day: "2028-02-29" } } } });
    await expect(getAIProvider()).resolves.toMatchObject({ today: { day: "2028-02-29" } });
  });

  test("every answer the backend gives is read - a key set and tested, and none yet", async () => {
    signedIn({ [GET]: [{ body: STATUS }, { body: FRESH }] });
    await expect(getAIProvider()).resolves.toEqual(STATUS);
    await expect(getAIProvider()).resolves.toEqual(FRESH);
  });

  // each field the screen draws from, of another shape: a failed read, never a screen that cannot be drawn
  const WRONG = [
    ["no provider", { provider: null }], ["key_set not a boolean", { key_set: "yes" }],
    ["key_set_at not a time", { key_set_at: "soon" }], ["key_set_by not a text", { key_set_by: 7 }],
    ["no model", { model: null }], ["no models", { models: [] }], ["a model without a name", { models: [{ id: "m" }] }],
    ["a model without an id", { models: [{ name: "M" }] }],
    ["per_run_cap not whole", { per_run_cap: 2.5 }], ["daily_draft_cap a text", { daily_draft_cap: "50" }],
    ["daily_cost_cap_cents below zero", { daily_cost_cap_cents: -1 }],
    ["ticked not a list", { ticked: null }], ["a tick without a name", { ticked: [{ id: "t1" }] }],
    ["a tick without an id", { ticked: [{ name: "Contoso" }] }],
    ["the last test without a time", { last_test: { ...STATUS.last_test, at: null } }],
    ["the last test's ok not a boolean", { last_test: { ...STATUS.last_test, ok: "true" } }],
    ["the last test's ms not whole", { last_test: { ...STATUS.last_test, ms: 1.5 } }],
    ["the last test without a model", { last_test: { ...STATUS.last_test, model: null } }],
    ["the last test without a status", { last_test: { ...STATUS.last_test, status: null } }],
    ["a last test ok whose status is a failure", { last_test: { ...STATUS.last_test, status: "authentication" } }],
    ["a last test failed whose status is ok", { last_test: { ...STATUS.last_test, ok: false } }],
    ["a last test failed with no status", { last_test: { ...STATUS.last_test, ok: false, status: null } }],
    ["no today", { today: null }], ["today's day not a day", { today: { ...STATUS.today, day: "20 Dec" } }],
    // K8-a-3: a day of the calendar that does not exist (Date rolls it on: "2026-02-31" would be drawn as 3 March)
    ["today's day not a real one", { today: { ...STATUS.today, day: "2026-02-31" } }],
    ["today's day the 30th of February", { today: { ...STATUS.today, day: "2028-02-30" } }],
    ["today's drafts below zero", { today: { ...STATUS.today, drafts: -1 } }],
    ["today's cost not whole", { today: { ...STATUS.today, cost_micro_usd: 0.5 } }],
    ["today's reserved missing", { today: { ...STATUS.today, reserved_micro_usd: undefined } }],
    ["drafts_off not a boolean", { drafts_off: 0 }], ["breaker_open not a boolean", { breaker_open: null }],
    ["updated_at not a time", { updated_at: "later" }], ["updated_by not a text", { updated_by: false }],
  ];
  test.each(WRONG)("%s: a failed read", async (_, change) => {
    signedIn({ [GET]: { body: { ...STATUS, ...change } } });
    await expect(getAIProvider()).rejects.toThrow(NOT_PROPER);
  });
  test("an answer that is not a record: a failed read", async () => {
    signedIn({ [GET]: { body: [STATUS] } });
    await expect(getAIProvider()).rejects.toThrow(NOT_PROPER);
  });
});

describe("the save (PUT /api/v1/ai-provider)", () => {
  test("the model and the caps alone: the form, no key, no code - and the status it answers", async () => {
    const server = signedIn({ [PUT]: { body: STATUS } });
    await expect(saveAIProvider(FORM)).resolves.toEqual(STATUS);
    const [sent] = server.sent(PUT);
    expect(sent.json()).toEqual(FORM);
    expect(sent.headers["X-CSRF-Token"]).toBe("csrf-1");
  });

  // made-up values of each API key's form: the API key, and the Console's key linked to a user account (K-h) with
  // dashes and underscores inside, as the Console's are
  test.each([
    ["the API key's", `sk-ant-api03-${"A".repeat(90)}`],
    ["the user-linked API key's", `sk-ant-usr-${"Ab1_-".repeat(19)}`],
  ])("a new key of %s form and its code are sent as given", async (_, key) => {
    const server = signedIn({ [PUT]: { body: STATUS } });
    await expect(saveAIProvider({ ...FORM, key, code: "123456" })).resolves.toEqual(STATUS);
    expect(server.sent(PUT)[0].json()).toEqual({ ...FORM, key, code: "123456" });
  });

  test("a save with a code is never sent again after the code to go on (TR-12)", async () => {
    const server = signedIn({ [PUT]: [PAUSED, { body: STATUS }], [CONFIRM]: { body: {} } });
    const saved = saveAIProvider({ ...FORM, code: "123456" });
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    await expect(saved).rejects.toMatchObject({ code: NOT_RESENT, message: CODE_FIRST });
    expect(server.sent(PUT)).toHaveLength(1);
  });

  test("a save without a code is sent again after the code to go on, as any request", async () => {
    const server = signedIn({ [PUT]: [PAUSED, { body: STATUS }], [CONFIRM]: { body: {} } });
    const saved = saveAIProvider(FORM);
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    await expect(saved).resolves.toEqual(STATUS);
    expect(server.sent(PUT)).toHaveLength(2);
  });

  test("an answer of another shape: made, its answer unread", async () => {
    signedIn({ [PUT]: { body: { ...STATUS, key_set: "yes" } } });
    await expect(saveAIProvider(FORM)).rejects.toMatchObject({ code: UNREAD_CHANGE, message: SAVE_UNREAD });
  });

  test("a refusal is the server's own sentence", async () => {
    signedIn({ [PUT]: { status: 422, body: { detail: "This is not an API key - create one under API keys in the "
      + "Console. Nothing was saved." } } });
    await expect(saveAIProvider({ ...FORM, key: "sk-ant-admin01-x", code: "1" })).rejects.toMatchObject({
      status: 422, message: "This is not an API key - create one under API keys in the Console. Nothing was saved." });
  });
});

describe("the key's removal (POST /api/v1/ai-provider/key/remove)", () => {
  test("the code alone - and the status it answers", async () => {
    const server = signedIn({ [REMOVE]: { body: FRESH } });
    await expect(removeAIKey("123456")).resolves.toEqual(FRESH);
    expect(server.sent(REMOVE)[0].json()).toEqual({ code: "123456" });
  });

  test("never sent again after the code to go on", async () => {
    const server = signedIn({ [REMOVE]: [PAUSED, { body: FRESH }], [CONFIRM]: { body: {} } });
    const removed = removeAIKey("123456");
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await confirmNetwork("654321");
    await expect(removed).rejects.toMatchObject({ code: NOT_RESENT });
    expect(server.sent(REMOVE)).toHaveLength(1);
  });

  test("an answer of another shape: removed, its answer unread", async () => {
    signedIn({ [REMOVE]: { body: { ...FRESH, today: null } } });
    await expect(removeAIKey("123456")).rejects.toMatchObject({ code: UNREAD_CHANGE, message: REMOVE_UNREAD });
  });
});

describe("the Test call (POST /api/v1/ai-provider/test)", () => {
  test("its body is {} - and its answer is read, ok or a failure's kind", async () => {
    const ok = { ok: true, ms: 812, model: "claude-opus-5-5", status: "ok" };
    const failed = { ok: false, ms: 140, model: "claude-opus-5-5", status: "authentication" };
    const server = signedIn({ [TEST]: [{ body: ok }, { body: failed }] });
    await expect(testAIKey()).resolves.toEqual(ok);
    await expect(testAIKey()).resolves.toEqual(failed);
    expect(server.sent(TEST).map((r) => r.json())).toEqual([{}, {}]);
  });

  test.each([
    ["ok not a boolean", { ok: "yes", status: "ok" }], ["ms not whole", { ms: 1.5 }], ["ms below zero", { ms: -1 }],
    ["no model", { model: null }], ["no status", { status: null }], ["ok with a failure's kind", { status: "timeout" }],
    ["failed with ok", { ok: false }], ["failed with no status", { ok: false, status: null }],
  ])("%s: made, its answer unread", async (_, change) => {
    signedIn({ [TEST]: { body: { ok: true, ms: 812, model: "claude-opus-5-5", status: "ok", ...change } } });
    await expect(testAIKey()).rejects.toMatchObject({ code: UNREAD_CHANGE, message: TEST_UNREAD });
  });
});

describe("the sample draft (POST /api/v1/ai-provider/sample)", () => {
  test("the model named, the simulated one asked for by name - every answer the backend gives is read", async () => {
    const refused = { ...SAMPLED, model_served: "claude-opus-5-5", draft: null, usage: [SAMPLED.usage[0]],
      stop_reason: "refusal", refusal_category: "cyber" };
    const server = signedIn({ [SAMPLE]: [{ body: SAMPLED }, { body: SIMULATED_SAMPLE }, { body: refused }] });
    await expect(sampleDraft({ model: "claude-sonnet-5-5" })).resolves.toEqual(SAMPLED);
    await expect(sampleDraft({ model: "claude-opus-5-5", use: "simulated" })).resolves.toEqual(SIMULATED_SAMPLE);
    await expect(sampleDraft({})).resolves.toEqual(refused);
    expect(server.sent(SAMPLE).map((r) => r.json())).toEqual([{ model: "claude-sonnet-5-5" },
      { model: "claude-opus-5-5", use: "simulated" }, {}]);
  });

  const WRONG = [
    ["another provider", { provider: "openai" }], ["no model asked", { model_asked: null }],
    ["model_served not a text", { model_served: 1 }],
    ["a draft without a subject", { draft: { ...DRAFT, subject: null } }],
    ["a draft without a sender role", { draft: { ...DRAFT, sender_role: undefined } }],
    ["a draft without a greeting", { draft: { ...DRAFT, greeting: 1 } }],
    ["a draft without a button", { draft: { ...DRAFT, button_label: null } }],
    ["a draft without a sign-off", { draft: { ...DRAFT, sign_off: null } }],
    ["paragraphs not a list", { draft: { ...DRAFT, paragraphs: "one" } }],
    ["a paragraph not a text", { draft: { ...DRAFT, paragraphs: ["one", 2] } }],
    ["red flags not a list", { draft: { ...DRAFT, red_flags: null } }],
    ["a red flag not a text", { draft: { ...DRAFT, red_flags: [null] } }],
    ["usage not a list", { usage: null }], ["an attempt without a type", { usage: [{ ...SAMPLED.usage[0], type: 1 }] }],
    ["an attempt without a model", { usage: [{ ...SAMPLED.usage[0], model: null }] }],
    ["an attempt's tokens not whole", { usage: [{ ...SAMPLED.usage[0], input_tokens: 1.5 }] }],
    ["an attempt's output below zero", { usage: [{ ...SAMPLED.usage[0], output_tokens: -1 }] }],
    ["the cost not whole", { cost_micro_usd: 0.5 }], ["the time below zero", { ms: -1 }],
    ["the stop reason not a text", { stop_reason: 1 }], ["the category not a text", { refusal_category: true }],
    ["the kind not a text", { error_kind: [] }], ["the label not a text", { label: 0 }],
  ];
  test.each(WRONG)("%s: made, its answer unread", async (_, change) => {
    signedIn({ [SAMPLE]: { body: { ...SAMPLED, ...change } } });
    await expect(sampleDraft({})).rejects.toMatchObject({ code: UNREAD_CHANGE, message: SAMPLE_UNREAD });
  });

  test("a simulated sample may name no model asked (it asked none) - Claude's must", async () => {
    signedIn({ [SAMPLE]: [{ body: { ...SIMULATED_SAMPLE, model_asked: null } }, { body: { ...SAMPLED,
      model_asked: null } }] });
    await expect(sampleDraft({ use: "simulated" })).resolves.toEqual({ ...SIMULATED_SAMPLE, model_asked: null });
    await expect(sampleDraft({})).rejects.toMatchObject({ code: UNREAD_CHANGE, message: SAMPLE_UNREAD });
  });

  test("simulated: the simulated provider's, or labelled by the server - else Claude's", () => {
    expect(isSimulated(SIMULATED_SAMPLE)).toBe(true);
    expect(isSimulated({ ...SIMULATED_SAMPLE, label: null })).toBe(true);
    expect(isSimulated({ ...SAMPLED, label: "Simulated - not written by Claude" })).toBe(true);
    expect(isSimulated(SAMPLED)).toBe(false);
  });
});
