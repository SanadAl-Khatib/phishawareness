// Phase 9c, R10-c (R10 (c) - PLAN_PHASE9C_BUILD.md section 7; decision 23 (1); SR-02): the live trace of a sent run,
// beside its demo inbox. The person chosen, large: each signal in the order it comes - sent, opened, clicked, looked for
// N s, focused a field, typed, sent the form, reported - with its time, and the depth; everyone in the run under it, a
// line each. It follows the poll (useRunPoll.js): a signal shows as it arrives, a poll that brings nothing new changes
// nothing on the page, a failed one is said and the trace stays. An Open shows at once; an end heard from the poll reads
// the run again. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "../../App.jsx";
import Simulations from "../Simulations.jsx";
import RunView from "./RunView.jsx";
import { STAY_SCORES_ABOVE_S, pointsOf, signals, whenOf } from "./trace.js";
import { LATE_MS, POLL_MS } from "./useRunPoll.js";
import { localClock, localDate } from "../../time.js";
import { backend } from "../../test/aiProvider.js";
import {
  COMPLETED, CONTEXT, CONTEXT_READ, HALTED, MANAGER, MESSAGES, MESSAGES_READ, PEOPLE, RUN, RUNS_READ, RUN_READ, SENT,
  TRACE_READ, act as change, message, ready, row, standIn, trace, traced,
} from "../../test/simRuns.js";
import { RUN_EXPLANATION_READ, calculated, explainedRun } from "../../test/explanation.js";
import { deferred, fakeServer, signIn } from "../../test/server.js";

const [ANA, BEN, CY] = PEOPLE;
const at = (minute) => `2026-12-22T06:${minute}Z`;
const DOWN = { status: 500, body: { detail: "The database is down." } };
const ALL = traced(ANA, { opened_at: at("16:10"), clicked_at: at("16:24"), longest_stay_s: 24, field_focus_at: at("16:31"),
  typed_at: at("16:48"), submitted_at: at("17:03"), compromise_depth: 57, penetration_ratio: 1 });

function drawn(run, answer, routes = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [RUN_READ(run.id)]: { body: run }, [MESSAGES_READ()]: { body: MESSAGES },
    [TRACE_READ()]: answer, ...calculated(run), ...routes });
  const view = render(<RunView tenantId="t1" id={run.id} made={run} context={CONTEXT} onBack={() => {}} />);
  return { server, ...view };
}
const panel = () => screen.getByRole("heading", { name: "Live trace" }).closest(".panel");
const live = () => within(panel());
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));
// the chosen person's steps, each [its words, its time], those that came and those that have not
const steps = (on) => [...panel().querySelectorAll(".trace-step")].filter((li) => li.classList.contains("on") === on)
  .map((li) => [li.querySelector(".trace-words").textContent, li.querySelector("time")?.textContent || ""]);
const depth = () => panel().querySelector(".trace-number").textContent;
const shownFor = () => live().getByRole("heading", { level: 3 }).textContent;
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("one person's signals (trace.js)", () => {
  const words = (vector, p) => signals(vector, p).map((s) => `${s.reached ? "+" : "-"} ${s.words}`);

  test("in the order they come; a link-only run has no form to look at, focus or send", () => {
    expect(words("credential_harvest", traced(ANA))).toEqual(["+ Sent", "- Opened", "- Clicked the link",
      "- Looked at the page", "- Focused a field", "- Typed without sending", "- Sent the form", "- Reported"]);
    expect(words("link_only", traced(ANA, { clicked_at: at("16:24") }))).toEqual(["+ Sent", "- Opened",
      "+ Clicked the link", "- Reported"]);
    expect(words("credential_harvest", ALL)).toEqual(["+ Sent", "+ Opened", "+ Clicked the link", "+ Looked for 24 s",
      "+ Focused a field", "+ Typed", "+ Sent the form", "- Reported"]);
  });

  // the beacon tells the typing whenever the landing page is hidden - a look at this console is enough -, and its time
  // stays when the form is then sent (the thirteenth check's model-3)
  test("typed without sending is said only while the form has not been sent; from then on it counts in the sent form",
    () => {
      const typed = (more) => signals("credential_harvest", traced(ANA, { typed_at: at("16:48"), ...more }))[5];
      expect(typed()).toMatchObject({ reached: true, words: "Typed without sending", note: "" });
      expect(typed({ submitted_at: at("17:03") })).toMatchObject({ reached: true, words: "Typed", at: at("16:48"),
        note: "counted in the sent form" });
      expect(typed({ typed_at: null, submitted_at: at("17:03") })).toMatchObject({ reached: false,
        words: "Typed without sending", note: "" });
    });

  // the most a run of each vector can come to (truth-1): every step once, but of two kinds that exclude each other the
  // larger - typing scores only while the form is not sent. The rule is constants.vector_max_depth's, read from the one
  // table it reads (H-d): what a person's details say they reached is of the same figure. (test_deepest_depth.py holds
  // MOST to the function itself.)
  test("the depth is said in points, of the most its email can come to - by the engine's constants", () => {
    const constants = backend("scoring", "constants.py");
    const points = Object.fromEntries([.../\nCD_POINTS = \{([^}]*)\}/.exec(constants)[1].matchAll(/"(\w+)": (\d+),/g)]
      .map(([, step, n]) => [step, Number(n)]));
    const reachable = (vector) => [...new RegExp(`\n {4}"${vector}": \\[([^\\]]*)\\]`).exec(constants)[1]
      .matchAll(/"(\w+)"/g)].map(([, step]) => step);
    const pairs = [.../\nSCORES_ONLY_WITHOUT = \{([^}]*)\}/.exec(constants)[1].matchAll(/"(\w+)": "(\w+)"/g)]
      .map(([, kind, other]) => [kind, other]);
    expect(pairs).toEqual([["typed_no_submit", "submitted"]]);
    expect(constants).toContain("\n            del points[min(kind, other, key=points.get)]\n");
    const smaller = ([kind, other]) => (points[kind] <= points[other] ? kind : other);
    for (const vector of ["credential_harvest", "link_only"]) {
      const steps = reachable(vector);
      const out = pairs.filter((pair) => pair.every((s) => steps.includes(s))).map(smaller);
      const most = steps.filter((s) => !out.includes(s)).reduce((sum, s) => sum + points[s], 0);
      expect(pointsOf(vector, traced(ANA)).most).toBe(most);
    }
    expect(backend("scoring", "engine.py")).toContain('if "typed_no_submit" in types '
      + 'and C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:');
    const said = (vector, more) => pointsOf(vector, traced(ANA, more));
    expect(said("credential_harvest", { compromise_depth: 57 })).toEqual({ most: 57, share: 100,
      words: "57 of at most 57 points" });
    expect(said("link_only", { compromise_depth: 17 })).toMatchObject({ share: 100, words: "17 of at most 17 points" });
    expect(said("credential_harvest", { compromise_depth: 22.8, reported_at: at("18:00") })).toEqual({ most: 57, share: 40,
      words: "22.8 of at most 57 points, after the report's credit" });
    expect(said("credential_harvest", {})).toMatchObject({ share: 0, words: "0 of at most 57 points" });
  });

  test("a stay says when it is too short to score: the engine's own threshold", () => {
    expect(backend("scoring", "constants.py")).toContain(`\nDWELL_THRESHOLD_SECONDS = ${STAY_SCORES_ABOVE_S} `);
    const stay = (longest_stay_s) => signals("credential_harvest", traced(ANA, { longest_stay_s }))[3];
    expect(stay(10)).toMatchObject({ reached: true, words: "Looked for 10 s", note: "scores above 10 s" });
    expect(stay(11)).toMatchObject({ reached: true, words: "Looked for 11 s", note: "" });
    expect(stay(0)).toMatchObject({ reached: true, words: "Looked for 0 s" });
    expect(stay(null)).toMatchObject({ reached: false, note: "" });
  });

  test("a report says what it does to the depth, by the engine's rule: alone it protects, with any engagement it is "
    + "partial credit", () => {
    const report = (more) => signals("credential_harvest", traced(ANA, { reported_at: at("18:00"), ...more })).pop();
    expect(report({ opened_at: at("16:10") })).toMatchObject({ reached: true, note: "without engaging - protective credit" });
    for (const more of [{ clicked_at: at("16:24") }, { longest_stay_s: 0 }, { field_focus_at: at("16:31") },
      { typed_at: at("16:48") }, { submitted_at: at("17:03") }]) {
      expect(report(more).note).toBe("also engaged - partial credit");
    }
    // the engine asks no order, and neither does the word: a report made first, the click after it (truth-3)
    expect(report({ reported_at: at("16:00"), clicked_at: at("16:24") }).note).toBe("also engaged - partial credit");
    expect(signals("credential_harvest", traced(ANA)).pop().note).toBe("");
    expect(backend("scoring", "constants.py")).toMatch(
      /ENGAGEMENT_EVENTS = frozenset\(\{\s*"clicked", "dwell", "field_focus", "typed_no_submit", "submitted",/);
  });

  test("a time is the clock's, to the second - with its day when it is not the send's", () => {
    expect(whenOf(at("16:24"), SENT.sent_at)).toBe(localClock(at("16:24")));
    const later = "2026-12-24T06:16:24Z";
    expect(whenOf(later, SENT.sent_at)).toBe(`${localDate(later)}, ${localClock(later)}`);
    expect(whenOf(null, SENT.sent_at)).toBe("");
  });
});

describe("the trace beside the inbox", () => {
  test("the person chosen, each signal with its time, and the depth; everyone else a line each", async () => {
    const answer = trace(SENT, [ALL, traced(BEN, { opened_at: at("18:31"), reported_at: at("18:52") }),
      traced(CY, { clicked_at: at("19:06"), longest_stay_s: 31, compromise_depth: 20, penetration_ratio: 0.351 })]);
    drawn(SENT, { body: answer });
    await waitFor(() => expect(shownFor()).toBe("Ana Lima"));
    expect(steps(true)).toEqual([["Sent", localClock(SENT.sent_at)], ["Opened", localClock(at("16:10"))],
      ["Clicked the link", localClock(at("16:24"))], ["Looked for 24 s", ""],
      ["Focused a field", localClock(at("16:31"))], ["Typed", localClock(at("16:48"))],
      ["Sent the form", localClock(at("17:03"))]]);
    expect(steps(false)).toEqual([["Reported", ""]]);
    expect(depth()).toBe("57");
    expect(panel()).toHaveTextContent("57 of at most 57 points");
    expect(panel().querySelector(".trace-bar > div").style.width).toBe("100%");
    expect(live().getByText("live")).toBeInTheDocument();
    const lines = within(live().getByRole("list", { name: "Everyone in the run" })).getAllByRole("button");
    expect(lines.map((b) => [b.querySelector(".trace-name").textContent, b.querySelector(".trace-last").textContent,
      b.querySelector(".trace-points").textContent, b.querySelectorAll(".trace-rung.on").length,
      b.getAttribute("aria-pressed")])).toEqual([
      ["Ana Lima", `Sent the form ${localClock(at("17:03"))}`, "57", 7, "true"],
      ["Ben Okoro", `Reported ${localClock(at("18:52"))}`, "0", 3, "false"],
      ["Cy Tran", "Looked for 31 s", "20", 3, "false"]]);
  });

  test("another person's steps are drawn anew - never one person's signals changing into another's", async () => {
    drawn(SENT, { body: trace(SENT, [ALL, traced(BEN)]) });
    await waitFor(() => expect(shownFor()).toBe("Ana Lima"));
    const bar = panel().querySelector(".trace-bar");
    await userEvent.setup().click(live().getByRole("button", { name: /^Ben Okoro/ }));
    expect(shownFor()).toBe("Ben Okoro");
    expect(bar.isConnected).toBe(false);
  });

  test("a person is chosen in either, and both show them", async () => {
    drawn(SENT, { body: trace(SENT, [ALL, traced(BEN), traced(CY)]) });
    const user = userEvent.setup();
    await waitFor(() => expect(shownFor()).toBe("Ana Lima"));
    await user.click(within(await screen.findByRole("group", { name: "Whose inbox" })).getByRole("button",
      { name: "Ben Okoro" }));
    expect(shownFor()).toBe("Ben Okoro");
    expect(steps(true)).toHaveLength(1);
    await user.click(live().getByRole("button", { name: /^Cy Tran/ }));
    expect(shownFor()).toBe("Cy Tran");
    expect(screen.getByText("to Cy Tran")).toBeInTheDocument();
    expect(screen.getByText("You stand in for", { exact: false }).textContent).toBe("You stand in for Cy Tran");
  });

  test("in a line, typing is one word: the line stays one line beside the others", async () => {
    drawn(SENT, { body: trace(SENT, [traced(ANA, { typed_at: at("16:48") }), traced(BEN)]) });
    await waitFor(() => expect(shownFor()).toBe("Ana Lima"));
    expect(live().getByRole("button", { name: /^Ana Lima/ }).querySelector(".trace-last"))
      .toHaveTextContent(new RegExp(`^Typed ${localClock(at("16:48"))}$`));
    expect(steps(true).pop()[0]).toBe("Typed without sending");
  });

  test("one person alone: no list under them", async () => {
    drawn(SENT, { body: trace(SENT, [ALL]) }, { [MESSAGES_READ()]: { body: MESSAGES.slice(0, 1) } });
    await waitFor(() => expect(shownFor()).toBe("Ana Lima"));
    expect(live().queryByRole("list", { name: "Everyone in the run" })).toBeNull();
  });

  test("nobody left in the run: said", async () => {
    drawn(SENT, { body: trace(SENT, []) }, { [MESSAGES_READ()]: { body: [] } });
    expect(await live().findByText(/Nobody is left in this run/)).toBeInTheDocument();
  });

  test("a person removed since their email was read: said, the others still shown", async () => {
    drawn(SENT, { body: trace(SENT, [traced(BEN), traced(CY)]) });
    expect(await live().findByText("Ana Lima is no longer in this run.")).toBeInTheDocument();
    expect(live().getByRole("button", { name: /^Ben Okoro/ })).toBeInTheDocument();
  });

  test("how People and the Overview come along: Recompute, and where it is", async () => {
    drawn(SENT, { body: trace(SENT) });
    expect(await live().findByText(/Press Recompute, at the top of the page, to bring People and the Overview along/))
      .toBeInTheDocument();
  });

  test("a run not sent yet: no trace, and none is asked for", () => {
    const { server } = drawn(ready(), { body: trace(RUN) });
    expect(screen.queryByRole("heading", { name: "Live trace" })).toBeNull();
    expect(server.sent(TRACE_READ())).toHaveLength(0);
  });

  test("the inbox cannot be read: the trace is still followed", async () => {
    drawn(SENT, { body: trace(SENT, [traced(ANA), ALL]) }, { [MESSAGES_READ()]: DOWN });
    expect(await screen.findByText("Couldn't read the inbox: The database is down.")).toBeInTheDocument();
    expect(shownFor()).toBe("Ana Lima");
  });
});

describe("as it comes", () => {
  test("a signal shows with the next poll, and so does the depth", async () => {
    vi.useFakeTimers();
    drawn(SENT, [{ body: trace(SENT, [traced(ANA)]) },
      { body: trace(SENT, [traced(ANA, { clicked_at: at("16:24"), compromise_depth: 15, penetration_ratio: 0.263 })]) }]);
    await wait(0);
    expect(steps(true)).toEqual([["Sent", localClock(SENT.sent_at)]]);
    expect(depth()).toBe("0");
    await wait(POLL_MS);
    expect(steps(true)).toEqual([["Sent", localClock(SENT.sent_at)], ["Clicked the link", localClock(at("16:24"))]]);
    expect(depth()).toBe("15");
  });

  test("a poll that brings nothing new changes nothing on the page - no flicker, no jump", async () => {
    vi.useFakeTimers();
    let reads = 0;
    const { server, container } = drawn(SENT, () => { reads += 1; return { body: trace(SENT, [ALL, traced(BEN)],
      { as_of: `2026-12-22T06:20:${10 + reads}Z` }) }; });
    await wait(0);
    expect(depth()).toBe("57");
    const changed = vi.fn();
    const watch = new MutationObserver(changed);
    watch.observe(container, { subtree: true, childList: true, attributes: true, characterData: true });
    await wait(POLL_MS * 4);
    watch.disconnect();
    expect(server.sent(TRACE_READ())).toHaveLength(5);
    expect(changed).not.toHaveBeenCalled();
  });

  test("a failed poll: said, the trace as last read, the next one asked - and then it is live again", async () => {
    vi.useFakeTimers();
    drawn(SENT, [{ body: trace(SENT, [ALL]) }, DOWN, { body: trace(SENT, [ALL]) }]);
    await wait(POLL_MS);
    expect(panel()).toHaveTextContent("The trace could not be read just now: The database is down. It is asked again "
      + "by itself.");
    expect(panel()).not.toHaveTextContent("Press Recompute");              // in its place: nothing on the page moves
    expect(live().getByText("not up to date")).toBeInTheDocument();
    expect(live().queryByText("live")).toBeNull();
    expect(live().queryByRole("button", { name: "Try again" })).toBeNull();
    expect(depth()).toBe("57");
    await wait(POLL_MS);
    expect(panel()).not.toHaveTextContent("could not be read");
    expect(live().getByText("live")).toBeInTheDocument();
  });

  test("no answer at all for 10 s: said, not called live - and the trace stays", async () => {
    vi.useFakeTimers();
    let reads = 0;
    drawn(SENT, () => { reads += 1; return reads === 1 ? { body: trace(SENT, [ALL]) } : new Promise(() => {}); });
    await wait(POLL_MS + 10_000);
    expect(live().getByText("not up to date")).toBeInTheDocument();
    expect(panel()).toHaveTextContent("The server has not answered for 10 seconds: the trace is as it was last read, and "
      + "goes on when it does.");
    expect(live().queryByRole("button", { name: "Try again" })).toBeNull();
    expect(depth()).toBe("57");
  });

  test("a refusal that ends the poll: said, and Try again asks again", async () => {
    vi.useFakeTimers();
    drawn(SENT, [{ status: 403, body: { detail: "Not allowed." } }, { body: trace(SENT, [ALL]) }]);
    await wait(POLL_MS * 3);
    expect(panel()).toHaveTextContent("The trace could not be read: Not allowed.");
    expect(panel()).not.toHaveTextContent("Reading the trace");
    expect(live().queryByText("live")).toBeNull();
    act(() => live().getByRole("button", { name: "Try again" }).click());
    await wait(0);
    expect(depth()).toBe("57");
  });

  test("an Open is in the trace at once, not with the next poll - and an email opened in another tab opens here",
    async () => {
      vi.useFakeTimers();
      const openedNow = trace(SENT, [traced(ANA, { opened_at: at("16:10"), compromise_depth: 2 }), traced(BEN)]);
      const openedThere = trace(SENT, [openedNow.people[0], traced(BEN, { opened_at: at("18:31") })]);
      const { server } = drawn(SENT, [{ body: trace(SENT, [traced(ANA), traced(BEN)]) }, { body: openedNow },
        { body: openedThere }], { [standIn("open", ANA)]: { body: message(ANA, { opened_at: at("16:10") }) } });
      await wait(0);
      act(() => screen.getByRole("button", { name: "Open" }).click());
      await wait(0);
      await wait(0);
      expect(server.sent(TRACE_READ())).toHaveLength(2);
      expect(steps(true)).toHaveLength(2);
      act(() => within(screen.getByRole("group", { name: "Whose inbox" })).getByRole("button",
        { name: "Ben Okoro" }).click());
      expect(screen.getByText(/^Not opened yet/)).toBeInTheDocument();
      await wait(POLL_MS);
      expect(screen.getByText("Hello Ben,")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
    });

  test("... and reported in another tab is reported here: its time, and no second Report", async () => {
    vi.useFakeTimers();
    drawn(SENT, [{ body: trace(SENT, [traced(ANA), traced(BEN), traced(CY)]) },
      { body: trace(SENT, [traced(ANA, { reported_at: at("18:52") }), traced(BEN), traced(CY)]) }]);
    await wait(0);
    expect(screen.getByRole("button", { name: "Report phishing" })).toBeInTheDocument();
    await wait(POLL_MS);
    expect(screen.getByText(`reported ${localClock(at("18:52"))}`)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Report phishing" })).toBeNull();
  });

  test("ended in another tab, its own read still on its way: neither live nor out of date - as it ended, and nothing is "
    + "offered", async () => {
    vi.useFakeTimers();
    drawn(SENT, { body: trace(HALTED, [ALL]) }, { [RUN_READ()]: () => new Promise(() => {}) });
    await wait(0);
    expect(live().getByText("as it ended")).toBeInTheDocument();
    expect(live().queryByText("not up to date")).toBeNull();
    expect(screen.queryByRole("button", { name: "Report phishing" })).toBeNull();
  });

  test("ended in another tab: the run is read again, once, and the trace is as it ended", async () => {
    vi.useFakeTimers();
    const { server } = drawn(SENT, [{ body: trace(SENT, [ALL]) }, { body: trace(HALTED, [ALL]) }],
      { [RUN_READ()]: { body: HALTED } });
    await wait(POLL_MS);
    await wait(POLL_MS * 4);
    expect(screen.getByText(/^Halted by/)).toBeInTheDocument();
    expect(server.sent(RUN_READ())).toHaveLength(1);
    expect(server.sent(TRACE_READ())).toHaveLength(3);                // ... and once as it ended
    expect(live().getByText("as it ended")).toBeInTheDocument();
    expect(live().queryByText("live")).toBeNull();
  });

  test("Halt pressed here: read once more, then no more", async () => {
    vi.useFakeTimers();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { server } = drawn(SENT, [{ body: trace(SENT, [traced(ANA)]) }, { body: trace(HALTED, [ALL]) }],
      { [change("halt")]: { body: HALTED } });
    await wait(0);
    act(() => screen.getByRole("button", { name: "Halt" }).click());
    await wait(0);
    await wait(POLL_MS * 4);
    expect(server.sent(TRACE_READ())).toHaveLength(2);
    expect(server.sent(RUN_READ())).toHaveLength(0);
    expect(depth()).toBe("57");
  });

  // the fourteenth check's ST-3: someone sends the form just before Halt - "as it ended" is said over figures read after
  // the end alone, on the trace and on the calculation under it
  describe("Halt pressed here, and the last read", () => {
    const calculation = () => screen.getByRole("heading", { name: "The calculation" }).closest(".panel");
    const states = () => [panel(), calculation()].map((p) => p.querySelector(".panel-head").lastElementChild.textContent);
    const before = trace(SENT, [traced(ANA, { clicked_at: at("16:24"), compromise_depth: 15 })]);
    async function halted(last, scores = {}) {
      vi.useFakeTimers();
      vi.spyOn(window, "confirm").mockReturnValue(true);
      drawn(SENT, [{ body: before }, last, { body: trace(HALTED, [ALL]) }],
        { [change("halt")]: { body: HALTED }, ...scores });
      await wait(0);
      expect(states()).toEqual(["live", "live"]);
      act(() => screen.getByRole("button", { name: "Halt" }).click());
      await wait(0);
      expect(screen.getByText(/^Halted by/)).toBeInTheDocument();
    }

    test("answers: until then it is being read, then both are as it ended", async () => {
      const last = deferred();
      await halted(() => last.promise);
      expect(states()).toEqual(["reading how it ended", "reading how it ended"]);
      expect(depth()).toBe("15");
      last.resolve({ body: trace(HALTED, [ALL]) });
      await wait(0);
      expect(states()).toEqual(["as it ended", "as it ended"]);
      expect(depth()).toBe("57");
    });

    test("fails for the trace: neither is as it ended - the calculation's steps are the trace's - until it is read again",
      async () => {
        await halted(DOWN);
        expect(states()).toEqual(["not up to date", "not up to date"]);
        expect(panel()).toHaveTextContent("The trace could not be read: The database is down.");
        act(() => live().getByRole("button", { name: "Try again" }).click());
        await wait(0);
        expect(states()).toEqual(["as it ended", "as it ended"]);
        expect(depth()).toBe("57");
      });

    test("fails for the scores: the calculation alone is not up to date", async () => {
      await halted({ body: trace(HALTED, [ALL]) }, { [RUN_EXPLANATION_READ()]: [{ body: explainedRun(SENT) }, DOWN] });
      expect(states()).toEqual(["as it ended", "not up to date"]);
    });

    test("is not answered for 10 s: neither is as it ended", async () => {
      await halted(() => new Promise(() => {}));
      await wait(LATE_MS);
      expect(states()).toEqual(["not up to date", "not up to date"]);
      expect(panel()).toHaveTextContent("The server has not answered for 10 seconds");
    });
  });

  test.each([["halted", HALTED], ["completed", COMPLETED]])("a %s run opened: read once", async (_, run) => {
    vi.useFakeTimers();
    const { server } = drawn(run, { body: trace(run, [ALL]) });
    await wait(POLL_MS * 5);
    expect(server.sent(TRACE_READ())).toHaveLength(1);
    expect(live().getByText("as it ended")).toBeInTheDocument();
  });

  test("the session ended on the server: the console signs out, and nothing more is asked", async () => {
    window.history.replaceState(null, "", "/#/simulations");
    signIn(MANAGER);
    const server = fakeServer({ [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: { body: [row(SENT)] },
      [RUN_READ()]: { body: SENT }, [MESSAGES_READ()]: { body: MESSAGES }, ...calculated(SENT),
      ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map((p) => [
        `GET /api/v1/tenants/t1/dashboard/${p}`, DOWN])),
      [TRACE_READ()]: [{ body: trace(SENT, [ALL]) }, { status: 401, body: { code: "signed_out",
        detail: "You are signed out." } }] });
    render(<App />);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Open" }));
    await waitFor(() => expect(depth()).toBe("57"));
    expect(await screen.findByRole("heading", { name: "You are signed out" }, { timeout: POLL_MS + 2000 })).toBeInTheDocument();
    vi.useFakeTimers();
    await wait(POLL_MS * 4);
    expect(server.sent(TRACE_READ())).toHaveLength(2);
  }, 15_000);

  test("two runs opened in quick succession: the first one's late answer is never drawn over the second's", async () => {
    signIn(MANAGER);
    const held = deferred();
    const other = { ...SENT, id: "r2", name: "Second run" };
    const theirs = trace(other, [traced(ANA, { compromise_depth: 15, clicked_at: at("16:24") })]);
    const server = fakeServer({ [CONTEXT_READ]: { body: CONTEXT }, [RUNS_READ]: { body: [row(SENT), row(other)] },
      [RUN_READ()]: { body: SENT }, [RUN_READ("r2")]: { body: other }, [MESSAGES_READ()]: { body: MESSAGES },
      [MESSAGES_READ("r2")]: { body: MESSAGES }, ...calculated(SENT), ...calculated(other), [TRACE_READ()]: () => held.promise,
      [TRACE_READ("r2")]: { body: theirs } });
    render(<Simulations tenantId="t1" />);
    const user = userEvent.setup();
    await user.click((await screen.findAllByRole("button", { name: "Open" }))[0]);
    await waitFor(() => expect(server.sent(TRACE_READ())).toHaveLength(1));
    await user.click(screen.getByRole("button", { name: "Back to the runs" }));
    await user.click((await screen.findAllByRole("button", { name: "Open" }))[1]);
    await waitFor(() => expect(depth()).toBe("15"));
    held.resolve({ body: trace(SENT, [ALL]) });
    await act(() => new Promise((resolve) => { setTimeout(resolve, 20); }));
    expect(depth()).toBe("15");
    expect(server.sent(TRACE_READ())).toHaveLength(1);
  });
});
