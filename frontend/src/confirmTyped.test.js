// Phase 8, the seventh browser look (C16's open point; chat 58 item 2): what was typed for the code question is kept
// with that question - in the page's memory, on the question itself (api.js `pause`) - so it lives exactly as long as
// the question: given back only for its own id; gone when the question is over - answered here or in another tab,
// another account at this tab, the session ended - and at a sign-out, also one the server answers busy (the question
// then stays, empty). A next question starts with nothing.
import { afterEach, describe, expect, test, vi } from "vitest";
import { confirmNetwork, getSummary, keepTyped, logout, setSession, typedFor } from "./api.js";
import { fakeServer } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const LOGOUT = "POST /api/v1/auth/logout";
const SCORED = { scored: 3, campaigns: 0, mean_hrs: 0, max_hrs: 0, mean_susceptibility: 0,
                 employees_with_breached_submission: 0 };
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                      code: "confirm_again" } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BEN = { ...ANA, email: "ben@example.test" };

let listening = [];
afterEach(() => {
  listening.forEach(([name, fn]) => window.removeEventListener(name, fn));
  listening = [];
});
// a read paused for the code: the question's id
async function aQuestion(routes = {}) {
  const asked = vi.fn();
  window.addEventListener("phish-confirm-again", asked);
  listening.push(["phish-confirm-again", asked]);
  fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [CONFIRM]: { body: { status: "ok" } }, ...routes });
  const answer = getSummary("t1");
  answer.catch(() => {});
  await vi.waitFor(() => expect(asked).toHaveBeenCalledTimes(1));
  return { id: asked.mock.calls[0][0].detail.id, answer };
}

describe("what was typed for the code question lives with the question", () => {
  test("given back for its own question only", async () => {
    setSession(ANA);
    const { id } = await aQuestion();
    expect(typedFor(id)).toBe("");
    keepTyped(id, "907");
    expect(typedFor(id)).toBe("907");
    expect(typedFor(id + 1)).toBe("");
    keepTyped(id + 1, "555");                       // another question's words are not taken
    expect(typedFor(id)).toBe("907");
    await confirmNetwork("907123");
  });

  test("gone when the question is answered - the next question starts with nothing", async () => {
    setSession(ANA);
    const { id, answer } = await aQuestion();
    keepTyped(id, "907");
    await confirmNetwork("907123");
    await answer;
    expect(typedFor(id)).toBe("");
    const next = await aQuestion();
    expect(next.id).not.toBe(id);
    expect(typedFor(next.id)).toBe("");
    await confirmNetwork("111222");
  });

  test("gone when another account signs in at this tab", async () => {
    setSession(ANA);
    const { id } = await aQuestion();
    keepTyped(id, "907");
    setSession(BEN);
    expect(typedFor(id)).toBe("");
  });

  test("gone at a sign-out - also one the server answers busy, where the question stays", async () => {
    setSession(ANA);
    const { id } = await aQuestion({ [LOGOUT]: { status: 503, headers: { "Retry-After": "5" },
                                                 body: { detail: "busy" } } });
    keepTyped(id, "907");
    expect(await logout()).toBe("busy");
    expect(typedFor(id)).toBe("");
    keepTyped(id, "907");                           // still the question waiting: typed again, kept again
    expect(typedFor(id)).toBe("907");
    await confirmNetwork("907123");
  });
});
