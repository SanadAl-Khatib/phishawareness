// The outside line goes by the order the requests were SENT, both ways (Phase 7b, review FX68 - the mirror of
// RQ1, N467). A refusal as outside whose answer comes back after a request sent LATER went through is old news:
// the network was let in again by then - it says nothing (before, it put the line back until the next success).
// A refusal of a request sent after the latest one that went through is said as before. The latest success counts
// whatever order the answers come back in, and the paused read asked again when the tab is shown counts as a
// request too - its success (sent after the refusal) ends the line, and a refusal sent before a success says
// nothing there either. Only fetch is replaced (src/test/server.js).
import { afterEach, expect, test, vi } from "vitest";
import { getCampaigns, getDepartments, getSummary, pendingQuestion, setSession } from "./api.js";
import { deferred, fakeServer } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
// a summary as the overview reads one (its reads are checked - K2): sent here as any read that goes through
const SCORED = { scored: 3, campaigns: 0, mean_hrs: 0, max_hrs: 0, mean_susceptibility: 0,
                 employees_with_breached_submission: 0 };
const DEPARTMENTS = "GET /api/v1/tenants/t1/dashboard/departments";
const CAMPAIGNS = "GET /api/v1/tenants/t1/dashboard/campaigns";
const OUTSIDE = { status: 401, body: { detail: "This network is outside the countries your organisation trusts. "
  + "An administrator must approve it. Your administrators have been told.", code: "outside_country" } };
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before.",
                                      code: "confirm_again" } };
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
function shownAgain() {
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
}

test("a refusal of a request sent before a later one went through says nothing - one sent after it is said",
  async () => {
    setSession(ANA);
    const held = deferred();
    const server = fakeServer({ [DEPARTMENTS]: [() => held.promise, OUTSIDE], [SUMMARY]: { body: SCORED } });
    const said = heard("phish-outside-country");
    const early = getDepartments("t1").catch((e) => e);  // sent first - from outside - and slow
    await vi.waitFor(() => expect(server.sent(DEPARTMENTS)).toHaveLength(1));
    expect(await getSummary("t1")).toEqual(SCORED);  // sent after it, from the trusted network: went through
    held.resolve(OUTSIDE);
    expect((await early).code).toBe("outside_country");    // the request itself still fails
    expect(said).not.toHaveBeenCalled();                   // old news: the network was let in by then
    await getDepartments("t1").catch(() => {});            // sent after the success, refused: said
    expect(said).toHaveBeenCalledTimes(1);
  });

test("the latest success counts, whatever order the answers come back in", async () => {
  setSession(ANA);
  const first = deferred();
  const refused = deferred();
  const third = deferred();
  const server = fakeServer({ [SUMMARY]: [() => first.promise, () => third.promise],
                              [DEPARTMENTS]: () => refused.promise });
  const said = heard("phish-outside-country");
  const one = getSummary("t1");                          // 1st
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(1));
  const two = getDepartments("t1").catch((e) => e);      // 2nd - from outside
  await vi.waitFor(() => expect(server.sent(DEPARTMENTS)).toHaveLength(1));
  const three = getSummary("t1");                        // 3rd
  await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(2));
  third.resolve({ body: SCORED });
  await three;
  first.resolve({ body: SCORED });               // the 1st comes back after the 3rd
  await one;
  refused.resolve(OUTSIDE);
  expect((await two).code).toBe("outside_country");
  expect(said).not.toHaveBeenCalled();                  // the 2nd was sent before the 3rd, which went through
});

test("the paused read asked again when the tab is shown: its success, sent after a refusal, ends the line",
  async () => {
    setSession(ANA);
    const server = fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [DEPARTMENTS]: OUTSIDE });
    heard("phish-confirm-again");
    const said = heard("phish-outside-country");
    const over = heard("phish-outside-over");
    const paused = getSummary("t1");                     // paused: the read the tab asks again
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    await getDepartments("t1").catch(() => {});          // refused: the line
    expect(said).toHaveBeenCalledTimes(1);
    shownAgain();                                        // the probe goes - after the refusal - and goes through
    expect(await paused).toEqual(SCORED);
    expect(over).toHaveBeenCalledTimes(1);
    expect(server.sent(SUMMARY)).toHaveLength(2);
  });

test("the paused read asked again when the tab is shown: its refusal, sent before a success, says nothing",
  async () => {
    setSession(ANA);
    const held = deferred();
    const server = fakeServer({ [SUMMARY]: [PAUSED, () => held.promise], [CAMPAIGNS]: { body: [] } });
    heard("phish-confirm-again");
    const said = heard("phish-outside-country");
    getSummary("t1").catch(() => {});                   // paused
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    shownAgain();                                        // the probe goes, and is slow
    await vi.waitFor(() => expect(server.sent(SUMMARY)).toHaveLength(2));
    expect(await getCampaigns("t1")).toEqual([]);        // sent after the probe: went through
    held.resolve(OUTSIDE);                               // the probe's refusal comes back after it
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(said).not.toHaveBeenCalled();
  });
