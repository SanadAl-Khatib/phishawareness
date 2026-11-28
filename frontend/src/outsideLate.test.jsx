// The running session's outside line and its late answers (Phase 7b, review FX50 - R7, RQ1; N467). Under Block a
// request from a network outside the trusted countries is refused (401 `outside_country`, no end): the console
// says the server's sentence until a request goes through again (api.js outsideSaid / outsideOver). An answer
// that comes late must not speak for the wrong moment or the wrong account:
// - a request sent BEFORE the latest refused one - it may have left from the network before it moved - that
//   succeeds late does not take the line away; one sent after it does (RQ1);
// - so a late success of an account the tab has left never takes away the next account's line (R7, M3);
// - a late refusal of an account the tab has left says nothing to the next account - in a request (R7, M2) and
//   in the paused read asked again when the tab is shown, whose answer is read after the account changed (M4).
// Only fetch is replaced (src/test/server.js) - for the probe, the reading of its answer is held as well.
import { afterEach, expect, test, vi } from "vitest";
import { getDepartments, getSummary, pendingQuestion, setSession } from "./api.js";
import { deferred, fakeServer } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
// a summary as the overview reads one (its reads are checked - K2): sent here as any read that goes through
const SCORED = { scored: 3, campaigns: 0, mean_hrs: 0, max_hrs: 0, mean_susceptibility: 0,
                 employees_with_breached_submission: 0 };
const DEPARTMENTS = "GET /api/v1/tenants/t1/dashboard/departments";
const OUTSIDE_SAID = "This network is outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told.";
const OUTSIDE = { status: 401, body: { detail: OUTSIDE_SAID, code: "outside_country" } };
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                      code: "confirm_again" } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const BEN = { role: "org_admin", tenant_id: "t1", email: "ben@example.test", department_scope: null };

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

test("a request sent before the refused one, answered late, leaves the line; one sent after it ends it (RQ1)",
  async () => {
    setSession(ANA);
    const held = deferred();
    const server = fakeServer({ [SUMMARY]: [() => held.promise, { body: SCORED }], [DEPARTMENTS]: OUTSIDE });
    const said = heard("phish-outside-country");
    const over = heard("phish-outside-over");
    const early = getSummary("t1");                    // sent first - from the trusted network - and slow
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
    await getDepartments("t1").catch(() => {});        // sent after it, from a network outside: refused
    expect(said).toHaveBeenCalledTimes(1);
    held.resolve({ body: SCORED });
    expect(await early).toEqual(SCORED);
    expect(over).not.toHaveBeenCalled();               // it left before the network moved: it proves nothing now
    expect(await getSummary("t1")).toEqual(SCORED);
    expect(over).toHaveBeenCalledTimes(1);             // sent after the refusal, it went through: the line goes
  });

test("the latest refused request counts, whatever order the refusals come back in", async () => {
  setSession(ANA);
  const first = deferred();
  const middle = deferred();
  const server = fakeServer({ [SUMMARY]: [() => first.promise, () => middle.promise], [DEPARTMENTS]: OUTSIDE });
  const over = heard("phish-outside-over");
  const earliest = getSummary("t1").catch((e) => e);  // 1st, from outside too - its refusal comes last
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
  const between = getSummary("t1");                   // 2nd, from the trusted network - slow
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(2));
  await getDepartments("t1").catch(() => {});         // 3rd, refused first
  first.resolve(OUTSIDE);
  expect((await earliest).code).toBe("outside_country");
  middle.resolve({ body: SCORED });
  await between;
  expect(over).not.toHaveBeenCalled();                // the 2nd was sent before the 3rd, the latest refused
});

test("a refusal of the paused read asked again when the tab is shown counts as a refused request too", async () => {
  setSession(ANA);
  const held = deferred();
  const server = fakeServer({ [SUMMARY]: [PAUSED, OUTSIDE], [DEPARTMENTS]: () => held.promise });
  heard("phish-confirm-again");
  const said = heard("phish-outside-country");
  const over = heard("phish-outside-over");
  getSummary("t1").catch(() => {});                   // paused: the read the tab asks again
  await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
  const slow = getDepartments("t1");                  // sent before the probe, from the trusted network
  await vi.waitFor(() => expect(server.sent(DEPARTMENTS)).toHaveLength(1));
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));          // shown again: the probe goes, refused
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
  await vi.waitFor(() => expect(said).toHaveBeenCalledTimes(1));
  held.resolve({ body: [] });
  await slow;
  expect(over).not.toHaveBeenCalled();                // sent before the probe: it proves nothing now
});

test("a late success of an account the tab has left never takes away the next account's line", async () => {
  setSession(ANA);
  const held = deferred();
  const server = fakeServer({ [SUMMARY]: () => held.promise, [DEPARTMENTS]: OUTSIDE });
  const over = heard("phish-outside-over");
  const late = getSummary("t1");                       // Ana's, slow
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
  setSession(BEN);                                     // Ben signs in at this browser
  await getDepartments("t1").catch(() => {});          // Ben's is refused: his line
  held.resolve({ body: SCORED });
  await late;
  expect(over).not.toHaveBeenCalled();
});

test("a late refusal of an account the tab has left says nothing to the next account", async () => {
  setSession(ANA);
  const held = deferred();
  const server = fakeServer({ [SUMMARY]: () => held.promise });
  const said = heard("phish-outside-country");
  const late = getSummary("t1").catch((e) => e);
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
  setSession(BEN);
  held.resolve(OUTSIDE);
  expect((await late).code).toBe("outside_country");  // Ana's request still fails as it should
  expect(said).not.toHaveBeenCalled();
});

test("the paused read asked again when the tab is shown: a refusal read after the account changed says nothing",
  async () => {
    setSession(ANA);
    const server = fakeServer({ [SUMMARY]: [PAUSED, OUTSIDE] });
    // the probe's answer is held while its body is read - Ben signs in meanwhile
    const reading = deferred();
    const gate = deferred();
    const fetched = globalThis.fetch;
    vi.stubGlobal("fetch", async (url, opts) => {
      const res = await fetched(url, opts);
      if (server.sent(SUMMARY).length < 2) return res;
      return { ok: res.ok, status: res.status, headers: res.headers,
               json: async () => { reading.resolve(); await gate.promise; return res.json(); } };
    });
    heard("phish-confirm-again");
    const said = heard("phish-outside-country");
    const paused = getSummary("t1").catch((e) => e);
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
    document.dispatchEvent(new Event("visibilitychange"));          // shown again: the probe goes
    if (had) Object.defineProperty(document, "visibilityState", had);
    else delete document.visibilityState;
    await reading.promise;
    setSession(BEN);
    gate.resolve();
    expect((await paused).status).toBe(401);           // Ana's paused read ended with her account
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(server.sent(SUMMARY)).toHaveLength(2);
    expect(said).not.toHaveBeenCalled();
  });
