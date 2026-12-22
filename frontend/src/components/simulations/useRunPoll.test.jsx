// Phase 9c, R10-c (R10 (c) - PLAN_PHASE9C_BUILD.md section 7; decision 23 (1); SR-02): the one poll of a sent run's page
// (useRunPoll.js), with what reads beside the trace (CC-b's run explanation) on the same timer. It asks at once, then
// POLL_MS after each answer - only while the run is running and the page is visible, one round at a time, however slow
// an answer is. A run that has ended is read once. A failed round is said and the next one asked; a refusal that asking
// again cannot change (401, 403, 404) stops it until it is asked for. An answer that comes after the run changed, or the
// view is gone, is never drawn. Fake timers; only fetch is replaced.
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { LATE_MS, useRunPoll, POLL_MS } from "./useRunPoll.js";
import { req } from "../../api.js";
import { COMPLETED, HALTED, MANAGER, PEOPLE, SENT, TRACE_READ, trace, traced } from "../../test/simRuns.js";
import { deferred, fakeServer, signIn } from "../../test/server.js";

const seenAs = (state) => {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  act(() => { document.dispatchEvent(new Event("visibilitychange")); });
};
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => {
  vi.useRealTimers();
  delete document.visibilityState;
});
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));
const DOWN = { status: 500, body: { detail: "The database is down." } };
const clicked = (at) => trace(SENT, [traced(PEOPLE[0], { clicked_at: at, compromise_depth: 15 })]);

function polled(run, answer, { more, onEnded = () => {} } = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [TRACE_READ()]: answer });
  const view = renderHook((props) => useRunPoll({ tenantId: "t1", onEnded, more, ...props }), { initialProps: { run } });
  return { server, asked: () => server.sent(TRACE_READ()).length, now: () => view.result.current, ...view };
}

describe("a running run", () => {
  test("asked at once, then POLL_MS after each answer - every 2 to 3 seconds", async () => {
    expect(POLL_MS).toBeGreaterThanOrEqual(2000);
    expect(POLL_MS).toBeLessThanOrEqual(3000);
    const first = trace(SENT);
    const next = clicked("2026-12-22T06:16:20Z");
    const { asked, now } = polled(SENT, [{ body: first }, { body: next }]);
    expect(now()).toMatchObject({ answers: {}, failed: {}, live: true });
    await wait(0);
    expect(asked()).toBe(1);
    expect(now().answers.trace).toEqual(first);
    await wait(POLL_MS - 1);
    expect(asked()).toBe(1);
    await wait(1);
    expect(asked()).toBe(2);
    expect(now().answers.trace).toEqual(next);
    await wait(POLL_MS * 3);
    expect(asked()).toBe(5);
    expect(now().live).toBe(true);
  });

  test("a slow answer: one request at a time, and the wait is counted from its answer", async () => {
    const held = deferred();
    let reads = 0;
    const { asked } = polled(SENT, () => { reads += 1; return reads === 1 ? held.promise : { body: trace(SENT) }; });
    await wait(POLL_MS * 4);
    expect(asked()).toBe(1);
    held.resolve({ body: trace(SENT) });
    await wait(0);
    expect(asked()).toBe(1);
    await wait(POLL_MS);
    expect(asked()).toBe(2);
  });

  test("hidden: nothing is asked; shown again: asked at once, then as before", async () => {
    const { asked } = polled(SENT, { body: trace(SENT) });
    await wait(0);
    seenAs("hidden");
    await wait(POLL_MS * 10);
    expect(asked()).toBe(1);
    seenAs("visible");
    await wait(0);
    expect(asked()).toBe(2);
    await wait(POLL_MS);
    expect(asked()).toBe(3);
  });

  test("opened while the page is hidden: asked when it is shown", async () => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
    const { asked } = polled(SENT, { body: trace(SENT) });
    await wait(POLL_MS * 2);
    expect(asked()).toBe(0);
    seenAs("visible");
    await wait(0);
    expect(asked()).toBe(1);
  });

  test("hidden while an answer is on its way: it is drawn, and no other is asked for until the page is shown", async () => {
    const held = deferred();
    let reads = 0;
    const { asked, now } = polled(SENT, () => { reads += 1; return reads === 1 ? held.promise : { body: trace(SENT) }; });
    await wait(0);
    seenAs("hidden");
    held.resolve({ body: clicked("2026-12-22T06:16:20Z") });
    await wait(POLL_MS * 3);
    expect(now().answers.trace.people[0].clicked_at).toBe("2026-12-22T06:16:20Z");
    expect(asked()).toBe(1);
  });

  test("shown again with an answer still on its way: no second request beside it; asked again as soon as it is back",
    async () => {
      const held = deferred();
      let reads = 0;
      const { asked } = polled(SENT, () => { reads += 1; return reads === 1 ? held.promise : { body: trace(SENT) }; });
      await wait(0);
      seenAs("hidden");
      seenAs("visible");
      await wait(POLL_MS);
      expect(asked()).toBe(1);
      held.resolve({ body: trace(SENT) });
      await wait(0);
      expect(asked()).toBe(2);
    });

  test("ask(): at once instead of waiting - what was just done shows now - and the timer starts again from it", async () => {
    const { asked, now } = polled(SENT, { body: trace(SENT) });
    await wait(POLL_MS - 100);
    act(() => now().ask());
    await wait(0);
    expect(asked()).toBe(2);
    await wait(POLL_MS - 1);
    expect(asked()).toBe(2);
    await wait(1);
    expect(asked()).toBe(3);
  });

  test("a failed round: said, the last answer kept, the next asked for - and it clears it", async () => {
    const { asked, now } = polled(SENT, [{ body: clicked("2026-12-22T06:16:20Z") }, DOWN, { body: trace(SENT) }]);
    await wait(POLL_MS);
    expect(now().failed.trace.message).toBe("The database is down.");
    expect(now().answers.trace.people[0].clicked_at).toBe("2026-12-22T06:16:20Z");
    expect(now().live).toBe(true);
    await wait(POLL_MS);
    expect(asked()).toBe(3);
    expect(now().failed).toEqual({});
  });

  test("told to wait by what is read beside the trace: the longest wait of the round is kept to", async () => {
    signIn(MANAGER);
    const busy = (seconds) => ({ status: 429, body: { detail: "Too many requests." }, headers: { "Retry-After": seconds } });
    const scores = "GET /api/v1/tenants/t1/scores";
    const server = fakeServer({ [TRACE_READ()]: [busy("5"), { body: trace(SENT) }], [scores]: [busy("20"), { body: {} }] });
    const more = { scores: () => req("/api/v1/tenants/t1/scores") };
    renderHook(() => useRunPoll({ tenantId: "t1", run: SENT, onEnded: () => {}, more }));
    await wait(19_999);
    expect(server.sent(TRACE_READ())).toHaveLength(1);
    await wait(1);
    expect(server.sent(TRACE_READ())).toHaveLength(2);
    expect(server.sent(scores)).toHaveLength(2);
  });

  test("told to wait (Retry-After): the next is asked no sooner", async () => {
    const { asked } = polled(SENT, [{ status: 429, body: { detail: "Too many requests." }, headers: { "Retry-After": "20" } },
      { body: trace(SENT) }]);
    await wait(19_999);
    expect(asked()).toBe(1);
    await wait(1);
    expect(asked()).toBe(2);
  });

  test.each([[401, "You are signed out."], [403, "Not allowed."], [404, "run not found"]])(
    "%i: asking again changes nothing - it stops, says so, and asks again only when told to", async (status, detail) => {
      const { asked, now } = polled(SENT, [{ status, body: { detail } }, { body: trace(SENT) }]);
      await wait(POLL_MS * 5);
      expect(asked()).toBe(1);
      expect(now()).toMatchObject({ failed: { trace: { status } }, live: false });
      seenAs("hidden");
      seenAs("visible");
      await wait(POLL_MS);
      expect(asked()).toBe(1);
    });

  // api.js: a network outside the trusted countries is no end - the next request from a trusted one simply works (SM-7)
  test("a 401 that ends nothing - the network outside the trusted countries: said, and asked again", async () => {
    const { asked, now } = polled(SENT, [{ status: 401, body: { code: "outside_country", detail: "This network." } },
      { body: trace(SENT) }]);
    await wait(0);
    expect(now()).toMatchObject({ failed: { trace: { status: 401 } }, live: true });
    await wait(POLL_MS);
    expect(asked()).toBe(2);
    expect(now().failed).toEqual({});
  });

  // a server that hangs answers nothing, not even a refusal (truth-7)
  test("no answer for 10 s: no longer live, still one request; the answer brings it back", async () => {
    const held = deferred();
    let reads = 0;
    const { asked, now } = polled(SENT, () => { reads += 1; return reads === 2 ? held.promise : { body: trace(SENT) }; });
    await wait(POLL_MS + 9_999);
    expect(now()).toMatchObject({ live: true, late: false });
    await wait(1);
    expect(now()).toMatchObject({ live: false, late: true, failed: {} });
    expect(now().answers.trace).toEqual(trace(SENT));
    await wait(60_000);
    expect(asked()).toBe(2);
    held.resolve({ body: clicked("2026-12-22T06:16:20Z") });
    await wait(0);
    expect(now()).toMatchObject({ live: true, late: false });
    await wait(POLL_MS);
    expect(asked()).toBe(3);
  });

  test("... and an end meanwhile starts anew: the ended run's own read is not late", async () => {
    let reads = 0;
    const { now, rerender } = polled(SENT, () => { reads += 1; return reads === 1 ? new Promise(() => {})
      : { body: trace(HALTED) }; });
    await wait(10_000);
    expect(now().late).toBe(true);
    rerender({ run: HALTED });
    expect(now().late).toBe(false);
    await wait(20_000);
    expect(now()).toMatchObject({ late: false, live: false });
    expect(now().answers.trace.status).toBe("halted");
  });

  // the run halted here while a round is on its way, which never answers (the fourteenth check's ST-7): that round is not
  // late for the ended run - 10 s later, or ever
  test("... and one given up at the end is never late after it", async () => {
    let reads = 0;
    const { now, rerender } = polled(SENT, () => { reads += 1; return reads === 1 ? new Promise(() => {})
      : { body: trace(HALTED) }; });
    await wait(4_000);
    rerender({ run: HALTED });
    await wait(0);
    expect(now()).toMatchObject({ late: false, atEnd: true });
    await wait(LATE_MS * 3);
    expect(now()).toMatchObject({ late: false, atEnd: true });
  });

  test("the view gone: nothing more is asked", async () => {
    const { asked, unmount } = polled(SENT, { body: trace(SENT) });
    await wait(0);
    unmount();
    seenAs("hidden");
    seenAs("visible");
    await wait(POLL_MS * 5);
    expect(asked()).toBe(1);
  });
});

describe("a run that has ended", () => {
  test.each([["halted", HALTED], ["completed", COMPLETED]])("%s: read once", async (_, run) => {
    const { asked, now } = polled(run, { body: trace(run) });
    expect(now().live).toBe(false);                                 // from the start, before its answer
    await wait(POLL_MS * 5);
    seenAs("hidden");
    seenAs("visible");
    await wait(POLL_MS);
    expect(asked()).toBe(1);
    expect(now()).toMatchObject({ live: false, failed: {} });
    expect(now().answers.trace.status).toBe(run.status);
  });

  test("its read failed: said, not asked again by itself - ask() asks again", async () => {
    const { asked, now } = polled(HALTED, [DOWN, { body: trace(HALTED) }]);
    await wait(POLL_MS * 3);
    expect(asked()).toBe(1);
    expect(now()).toMatchObject({ live: false, failed: { trace: { status: 500 } } });
    act(() => now().ask());
    await wait(POLL_MS * 3);
    expect(asked()).toBe(2);
    expect(now().failed).toEqual({});
  });

  test("heard from the poll (ended in another tab): its answer is drawn, the poll stops, and the page is told once",
    async () => {
      const onEnded = vi.fn();
      const { asked, now } = polled(SENT, [{ body: trace(SENT) }, { body: trace(HALTED) }], { onEnded });
      await wait(POLL_MS * 5);
      expect(asked()).toBe(2);
      expect(now().answers.trace.status).toBe("halted");
      expect(now().live).toBe(false);
      expect(onEnded).toHaveBeenCalledTimes(1);
    });

  // `atEnd` (the fourteenth check's ST-3): what is drawn was read once the run had ended - never so before that read
  test("what was read is of the ended run only once a round asked after its end, or telling it, has answered", async () => {
    const last = deferred();
    const { now, rerender } = polled(SENT, [{ body: trace(SENT) }, () => last.promise]);
    await wait(0);
    expect(now().atEnd).toBe(false);
    rerender({ run: HALTED });
    await wait(1_000);
    expect(now()).toMatchObject({ atEnd: false, late: false });
    last.resolve({ body: trace(HALTED) });
    await wait(0);
    expect(now().atEnd).toBe(true);
  });

  test("... told by the poll it is at once, and stays so while the run and it are read again", async () => {
    let reads = 0;
    const { now, rerender } = polled(SENT, () => { reads += 1; return reads < 3 ? { body: trace(reads === 1 ? SENT : HALTED) }
      : new Promise(() => {}); });
    await wait(POLL_MS);
    expect(now().atEnd).toBe(true);
    rerender({ run: HALTED });
    await wait(0);
    expect(reads).toBe(3);
    expect(now().atEnd).toBe(true);
  });

  test("ended on this page: read once more as it ended - an answer asked for before that is never drawn", async () => {
    const held = deferred();
    const onEnded = vi.fn();
    let reads = 0;
    const last = trace(HALTED, [traced(PEOPLE[0], { submitted_at: "2026-12-22T06:39:59Z" })]);
    const { asked, now, rerender } = polled(SENT, () => { reads += 1; return reads === 1 ? held.promise : { body: last }; },
      { onEnded });
    await wait(0);
    rerender({ run: HALTED });
    await wait(0);
    expect(asked()).toBe(2);
    expect(now().answers.trace).toEqual(last);
    held.resolve({ body: trace(SENT) });
    await wait(POLL_MS * 3);
    expect(now().answers.trace).toEqual(last);
    expect(asked()).toBe(2);
    expect(onEnded).not.toHaveBeenCalled();
  });
});

describe("what is read beside the trace (`more`), on the same timer", () => {
  test("one round: each once, together, for the same run; the next only when both have answered", async () => {
    const held = deferred();
    const explanation = vi.fn().mockReturnValueOnce(held.promise).mockResolvedValue({ n: 2 });
    const { asked, now } = polled(SENT, { body: trace(SENT) }, { more: { explanation } });
    await wait(POLL_MS * 3);
    expect(asked()).toBe(1);
    expect(explanation).toHaveBeenCalledTimes(1);
    expect(explanation).toHaveBeenCalledWith("t1", "r1");
    await act(async () => { held.resolve({ n: 1 }); });
    expect(now().answers).toEqual({ trace: trace(SENT), explanation: { n: 1 } });
    await wait(POLL_MS);
    expect(asked()).toBe(2);
    expect(now().answers.explanation).toEqual({ n: 2 });
  });

  test("one of them failing is said for it alone, whatever it throws - the other is drawn, the poll goes on", async () => {
    const explanation = vi.fn().mockResolvedValueOnce({ n: 1 }).mockRejectedValueOnce(Object.assign(new Error("No."),
      { status: 404 })).mockImplementationOnce(() => { throw new Error("Broken."); }).mockResolvedValue({ n: 4 });
    const { asked, now } = polled(SENT, { body: trace(SENT) }, { more: { explanation } });
    await wait(POLL_MS);
    expect(now().failed.explanation.message).toBe("No.");
    expect(now().failed.trace).toBeUndefined();
    expect(now().answers.explanation).toEqual({ n: 1 });
    await wait(POLL_MS);
    expect(now().failed.explanation.message).toBe("Broken.");
    await wait(POLL_MS);
    expect(asked()).toBe(4);
    expect(now().failed).toEqual({});
    expect(now().answers.explanation).toEqual({ n: 4 });
  });
});
