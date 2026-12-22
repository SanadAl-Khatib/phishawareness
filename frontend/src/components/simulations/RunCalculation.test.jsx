// Phase 9c, CC-b (C6 - PLAN_PHASE9C_BUILD.md section 8; decisions 23 (1), 29 (1); SR-02; the ninth check's tr-2): how a
// sent run's events come to a score, under its demo inbox and its live trace. For the person chosen there: what each
// signal added to the depth as it came, what added nothing and why, the depth x their tier's weight = the risk of this
// campaign, and the HRS before the run and now, each in its band; everyone in the run a line each. The points are the
// server's own constants (the scoring model, read once) and the rules the engine's, held here to engine.py and
// constants.py as text; the depth, the tier, the risk and the scores are the server's figures (N3332: the tier the person
// is scored on now, never the send's). It is read on the page's one poll, beside the
// trace; a poll that brings nothing new changes nothing. Someone who has left is in the trace and has no score: said.
// Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import RunView from "./RunView.jsx";
import { workedOut } from "./calculation.js";
import ScoreExplanation from "../ScoreExplanation.jsx";
import { POLL_MS } from "./useRunPoll.js";
import { localClock } from "../../time.js";
import { backend } from "../../test/aiProvider.js";
import {
  MODEL, MODEL_READ, RUN_EXPLANATION_READ, RUN_SCORES, calculated, explained, explainedRun,
} from "../../test/explanation.js";
import {
  COMPLETED, CONTEXT, HALTED, MANAGER, MESSAGES, MESSAGES_READ, PEOPLE, RUN_READ, SENT, TRACE_READ, act as change, trace,
  traced,
} from "../../test/simRuns.js";
import { fakeServer, signIn } from "../../test/server.js";

const [ANA, BEN, CY] = PEOPLE;
const C = MODEL.constants;
const at = (minute) => `2026-12-22T06:${minute}Z`;
const DOWN = { status: 500, body: { detail: "The database is down." } };
// the three people of test/explanation.js's RUN_SCORES, each with the depth the engine gives their events and its share
// of the 57 a sign-in page can come to: 57 / 57 = 1, 6.8 / 57 = 0.1193
const ANA_SENT = traced(ANA, { opened_at: at("16:10"), clicked_at: at("16:24"), longest_stay_s: 24,
  field_focus_at: at("16:31"), typed_at: at("16:48"), submitted_at: at("17:03"), compromise_depth: 57,
  penetration_ratio: 1 });
const BEN_REPORTED = traced(BEN, { opened_at: at("18:31"), reported_at: at("18:52") });
const CY_REPORTED = traced(CY, { opened_at: at("19:02"), clicked_at: at("19:06"), reported_at: at("19:40"),
  compromise_depth: 6.8, penetration_ratio: 0.119 });
const ALL = [ANA_SENT, BEN_REPORTED, CY_REPORTED];
// Ana's scores while she is only sent the run: as before it
const UNTOUCHED = { ...RUN_SCORES[0], hrs_now: 20.2, band_now: "Low", run_share: 0, cd: 0, r: 0 };

function drawn(run = SENT, routes = {}) {
  signIn(MANAGER);
  const server = fakeServer({ [RUN_READ(run.id)]: { body: run }, [MESSAGES_READ()]: { body: MESSAGES },
    [TRACE_READ()]: { body: trace(run, ALL) }, ...calculated(run), ...routes });
  const view = render(<RunView tenantId="t1" id={run.id} made={run} context={CONTEXT} onBack={() => {}} />);
  return { server, user: userEvent.setup(), ...view };
}
const panel = () => screen.getByRole("heading", { name: "The calculation" }).closest(".panel");
const calc = () => within(panel());
const wait = (ms) => act(() => vi.advanceTimersByTimeAsync(ms));
const ready = () => waitFor(() => expect(panel().querySelector(".calc-steps")).not.toBeNull());
const said = (li) => [li.querySelector(".trace-words").textContent, li.querySelector("time")?.textContent || "",
  li.querySelector(".calc-points").textContent, li.querySelector(".trace-note")?.textContent || ""];
const steps = () => [...panel().querySelectorAll(".trace-step.on")].map(said);
const total = () => panel().querySelector(".calc-total").textContent;
const equation = () => [...panel().querySelectorAll(".calc-part")].map((p) => [p.querySelector(".calc-figure").textContent,
  p.querySelector(".calc-words").textContent]);
const scores = () => [...panel().querySelectorAll(".calc-score")].map((s) => [s.querySelector(".calc-words").textContent,
  s.querySelector(".calc-figure").textContent, s.querySelector(".chip").textContent]);
const lines = () => within(calc().getByRole("table")).getAllByRole("row").slice(1)
  .map((r) => [...r.children].map((c) => c.textContent));
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("what a person's events come to (calculation.js)", () => {
  const work = (p, vector = "credential_harvest") => workedOut(vector, p, C);
  const gave = (p) => work(p).steps.filter((s) => s.reached).map((s) => [s.key, s.gave, s.note]);
  const did = { opened_at: at("16:10"), clicked_at: at("16:24"), field_focus_at: at("16:31") };

  test("each signal adds the points of its step in constants.py, and they are the depth", () => {
    expect(gave(traced(ANA, { ...did, longest_stay_s: 24, typed_at: at("16:48"), compromise_depth: 37 }))).toEqual([
      ["sent", "0", "being sent it adds nothing"], ["opened", "+2", ""], ["clicked", "+15", ""], ["stay", "+5", ""],
      ["focus", "+5", ""], ["typed", "+10", ""]]);
    const points = /\nCD_POINTS = \{([^}]*)\}/.exec(backend("scoring", "constants.py"))[1];
    for (const [stage, n] of [["opened", 2], ["clicked", 15], ["dwell_over_threshold", 5], ["field_focus", 5],
      ["typed_no_submit", 10], ["submitted", 30]]) expect(points).toMatch(new RegExp(`"${stage}": ${n},`));
  });

  test("typing adds nothing once the form is sent: one or the other counts, by the engine's rule", () => {
    expect(gave(ANA_SENT)).toEqual([["sent", "0", "being sent it adds nothing"], ["opened", "+2", ""],
      ["clicked", "+15", ""], ["stay", "+5", ""], ["focus", "+5", ""],
      ["typed", "0", "the form was sent instead"], ["submitted", "+30", ""]]);
    expect(work(ANA_SENT)).toMatchObject({ sum: "2 + 15 + 5 + 5 + 30", depth: 57, rule: null });
    expect(backend("scoring", "engine.py")).toContain('\n    if "typed_no_submit" in types and '
      + 'C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:\n        add("typed_no_submit", ');
    expect(backend("scoring", "constants.py")).toContain('\nSCORES_ONLY_WITHOUT = {"typed_no_submit": "submitted"}\n');
  });

  test("a stay adds nothing up to the threshold the server scores by", () => {
    const stay = (longest_stay_s, c = C) => workedOut("credential_harvest", traced(ANA, { longest_stay_s }), c).steps[3];
    expect(stay(10)).toMatchObject({ gave: "0", note: "scores above 10 s" });
    expect(stay(11)).toMatchObject({ gave: "+5", note: "" });
    expect(stay(0)).toMatchObject({ gave: "0", note: "scores above 10 s" });
    expect(stay(11, { ...C, DWELL_THRESHOLD_SECONDS: 20 })).toMatchObject({ gave: "0", note: "scores above 20 s" });
    expect(backend("scoring", "engine.py")).toContain("(e.value or 0) > C.DWELL_THRESHOLD_SECONDS\n");
  });

  test("a report after engaging multiplies the depth; without engaging it takes it to 0",
    () => {
      expect(gave(CY_REPORTED)).toEqual([["sent", "0", "being sent it adds nothing"], ["opened", "+2", ""],
        ["clicked", "+15", ""], ["reported", "x 0.4", "also engaged - partial credit"]]);
      expect(work(CY_REPORTED)).toMatchObject({ rule: "partial_credit", sum: "(2 + 15) x 0.4", depth: 6.8 });
      expect(gave(BEN_REPORTED).pop()).toEqual(["reported", "to 0", "without engaging - protective credit"]);
      expect(work(BEN_REPORTED)).toMatchObject({ rule: "protective", sum: "", depth: 0 });
      const engine = backend("scoring", "engine.py");
      expect(engine).toContain("\n    elif reported:  # reported, but also engaged -> dampen\n"
        + "        cd *= C.REPORTED_AFTER_CLICK_MULTIPLIER\n");
      expect(engine).toContain("\n    if reported_without_engagement:\n        cd = 0.0\n");
      expect(engine).toContain("\n        r_sev = cd * t_sev\n");              // the equation the view draws
    });

  test("only sent: scored by nothing yet", () => {
    expect(work(traced(ANA))).toMatchObject({ onlySent: true, sum: "", depth: 0 });
    expect(work(traced(ANA, { opened_at: at("16:10"), compromise_depth: 2 }))).toMatchObject({ onlySent: false, sum: "2" });
    expect(work(BEN_REPORTED).onlySent).toBe(false);
    expect(work(traced(ANA, { reported_at: at("16:10") }))).toMatchObject({ onlySent: false, sum: "" });
    expect(work(traced(ANA, { longest_stay_s: 3 }))).toMatchObject({ onlySent: false, sum: "" });
  });

  test("a link-only run has no form: its steps are the ones its trace shows", () => {
    expect(work(CY_REPORTED, "link_only").steps.map((s) => s.key)).toEqual(["sent", "opened", "clicked",
      "reported"]);
  });

  test("steps that do not come to the server's depth are never drawn as its sum: the depth is the server's", () => {
    expect(work({ ...ANA_SENT, compromise_depth: 60 })).toMatchObject({ sum: "", depth: 60 });
    expect(work({ ...CY_REPORTED, compromise_depth: 6.81 }).sum).toBe("");
  });

  test("a local run reaches neither of the engine's caps, so none is drawn", () => {
    const most = C.CD_POINTS.opened + C.CD_POINTS.clicked + C.CD_POINTS.dwell_over_threshold + C.CD_POINTS.field_focus
      + C.CD_POINTS.submitted;
    expect(most).toBeLessThanOrEqual(C.CD_CAP);
    expect(most * C.TIER_SEVERITY[3]).toBeLessThanOrEqual(C.CAMPAIGN_RISK_CAP);
    const constants = backend("scoring", "constants.py");
    expect(constants).toMatch(/\nCD_CAP = 100 /);
    expect(constants).toContain("\nCAMPAIGN_RISK_CAP = 100.0\n");
    expect(constants).toContain("\nTIER_SEVERITY = {1: 1.0, 2: 1.3, 3: 1.6}\n");
    expect(constants).toMatch(/\nREPORTED_AFTER_CLICK_MULTIPLIER = 0\.4\nPROTECTIVE_CREDIT_R = -10\.0 /);
    expect(constants).toMatch(/\nDWELL_THRESHOLD_SECONDS = 10 /);
  });
});

describe("under the inbox and the trace", () => {
  test("the person chosen: what each signal added, the depth x the tier's weight = the risk, the HRS before and now",
    async () => {
      drawn();
      await ready();
      expect(calc().getByRole("heading", { name: "Ana Lima" })).toBeInTheDocument();
      expect(steps()).toEqual([
        ["Sent", localClock(SENT.sent_at), "0", "being sent it adds nothing"],
        ["Opened", localClock(at("16:10")), "+2", ""], ["Clicked the link", localClock(at("16:24")), "+15", ""],
        ["Looked for 24 s", "", "+5", ""], ["Focused a field", localClock(at("16:31")), "+5", ""],
        ["Typed", localClock(at("16:48")), "0", "the form was sent instead"],
        ["Sent the form", localClock(at("17:03")), "+30", ""]]);
      expect([...panel().querySelectorAll(".trace-step:not(.on)")].map(said)).toEqual([["Reported", "", "", ""]]);
      expect(total()).toBe("2 + 15 + 5 + 5 + 30= 57");
      expect(equation()).toEqual([["57", "the depth (CD)"], ["1.3", "Tier 2's weight"],
        ["74.1", "the risk of this campaign (r)"]]);
      await waitFor(() => expect(scores()).toEqual([["HRS before the run", "20.2", "Low"], ["HRS now", "64.7", "High"]]));
      expect(panel()).toHaveTextContent("Without this run it would be 20.2 now: the run's share is +44.5.");
      expect(panel().querySelectorAll(".meter")).toHaveLength(2);
    });

  test("the person chosen in the inbox, the trace or here is the one worked out, and the calculation is drawn anew",
    async () => {
      const { user } = drawn();
      await ready();
      const first = panel().querySelector(".calc-steps");
      await user.click(within(screen.getByRole("group", { name: "Whose inbox" })).getByRole("button", { name: "Cy Tran" }));
      expect(first.isConnected).toBe(false);
      expect(steps().pop()).toEqual(["Reported", localClock(at("19:40")), "x 0.4", "also engaged - partial credit"]);
      expect(total()).toBe("(2 + 15) x 0.4= 6.8");
      expect(equation().map(([figure]) => figure)).toEqual(["6.8", "1.3", "8.84"]);
      expect(panel()).toHaveTextContent("Without this run it would be 0.0 now: the run's share is +8.8.");
      await user.click(calc().getByRole("button", { name: "Ben Okoro" }));
      expect(screen.getByText("to Ben Okoro")).toBeInTheDocument();
      expect(total()).toBe("reported without engaging: the depth is 0= 0");
      expect(equation()).toEqual([["-10", "the risk of this campaign (r): the protective credit, in place of 0 x 1.3"]]);
      expect(panel().querySelector(".calc-equation")).not.toHaveTextContent("=");           // never "0 = -10"
      expect(scores()).toEqual([["HRS before the run", "49.0", "Moderate"], ["HRS now", "34.8", "Moderate"]]);
      expect(panel()).toHaveTextContent("Without this run it would be 49.0 now: the run's share is -14.2.");
    });

  test("everyone in the run, a line each: the depth, the weight, the risk, the HRS before and now", async () => {
    drawn();
    await ready();
    await waitFor(() => expect(lines()).toEqual([
      ["Ana Lima", "57", "x 1.3", "74.1", "20.2 Low", "64.7 High"],
      ["Ben Okoro", "0", "protective credit", "-10", "49.0 Moderate", "34.8 Moderate"],
      ["Cy Tran", "6.8", "x 1.3", "8.84", "0.0 Low", "8.8 Low"]]));
    expect(calc().getByRole("button", { name: "Ana Lima" })).toHaveAttribute("aria-pressed", "true");
    expect(calc().getByRole("button", { name: "Ben Okoro" })).toHaveAttribute("aria-pressed", "false");
  });

  test("one person alone: no list of everyone", async () => {
    drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, [ANA_SENT]) }, [MESSAGES_READ()]: { body: MESSAGES.slice(0, 1) } });
    await ready();
    expect(calc().queryByRole("table")).toBeNull();
  });

  test("only sent so far: nothing is scored yet, and it says so", async () => {
    drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, [traced(ANA), ...ALL.slice(1)]) },
      ...calculated(SENT, [UNTOUCHED, ...RUN_SCORES.slice(1)]) });
    await ready();
    expect(total()).toBe("nothing added yet= 0");
    expect(equation().map(([figure]) => figure)).toEqual(["0", "1.3", "0"]);
    expect(panel()).toHaveTextContent("Only sent so far: this run is no part of the HRS until the person does something.");
  });

  // an ended run's links and inbox record nothing any more (recipients.landing_events, the server's refusals): nobody can
  // still do anything, so no sentence of it waits for them (N3710)
  describe("only sent, and the run is over", () => {
    const onlySent = (run) => ({ body: trace(run, [traced(ANA), ...ALL.slice(1)]) });
    const share = () => panel().querySelector(".calc-share").textContent;

    test.each([["halted", HALTED], ["completed", COMPLETED]])("a %s run: it ended before they did anything, and nothing is "
      + "waited for", async (_, run) => {
      drawn(run, { [TRACE_READ()]: onlySent(run), ...calculated(run, [UNTOUCHED, ...RUN_SCORES.slice(1)]) });
      await ready();
      await waitFor(() => expect(share()).toBe("Only sent: the run ended before they did anything with it, so it is no part "
        + "of the HRS."));
      expect(total()).toBe("nothing added= 0");
      expect(panel()).not.toHaveTextContent(/so far|until|yet/);
    });

    test("someone who did something before the end: their share, as while it ran", async () => {
      const { user } = drawn(HALTED, { [TRACE_READ()]: onlySent(HALTED),
        ...calculated(HALTED, [UNTOUCHED, ...RUN_SCORES.slice(1)]) });
      await ready();
      await user.click(calc().getByRole("button", { name: "Cy Tran" }));
      expect(share()).toBe("Without this run it would be 0.0 now: the run's share is +8.8.");
    });

    // what they did just before Halt is not read yet (N3655): not "until", for the run is over, and not "before they did
    // anything", for that is not known
    test("Halt pressed here: nothing is said of the end until the read after it has answered", async () => {
      vi.useFakeTimers();
      vi.spyOn(window, "confirm").mockReturnValue(true);
      drawn(SENT, { [TRACE_READ()]: [onlySent(SENT), DOWN, onlySent(HALTED)], [change("halt")]: { body: HALTED },
        ...calculated(SENT, [UNTOUCHED, ...RUN_SCORES.slice(1)]) });
      await wait(0);
      expect(share()).toMatch(/until the person does something\.$/);
      act(() => screen.getByRole("button", { name: "Halt" }).click());
      await wait(0);
      expect(calc().getByText("not up to date")).toBeInTheDocument();
      expect(share()).toBe("Only sent so far: this run is no part of the HRS.");
      act(() => screen.getAllByRole("button", { name: "Try again" })[0].click());
      await wait(0);
      expect(calc().getByText("as it ended")).toBeInTheDocument();
      expect(share()).toMatch(/^Only sent: the run ended before they did anything/);
    });
  });

  test("the weight and the risk are of the tier the person is scored on now, never the one they were sent - and the "
    + "risk is the server's, not worked out here", async () => {
    const run = { ...SENT, tier: 3, people: [{ ...ANA, effective_tier: 2 }, { ...BEN, effective_tier: 3 },
      { ...CY, effective_tier: 3 }] };                                    // a manager added for Ana since, Cy's taken off
    const now = [{ ...RUN_SCORES[0], tier: 3, r: 91.2 }, ...RUN_SCORES.slice(1)];
    const { user } = drawn(run, calculated(run, now));
    await ready();
    expect(equation()).toEqual([["57", "the depth (CD)"], ["1.6", "Tier 3's weight"],
      ["91.2", "the risk of this campaign (r)"]]);
    await user.click(calc().getByRole("button", { name: "Cy Tran" }));
    expect(equation()).toEqual([["6.8", "the depth (CD)"], ["1.3", "Tier 2's weight"],
      ["8.84", "the risk of this campaign (r)"]]);
    expect(lines().map((line) => line.slice(1, 4))).toEqual([["57", "x 1.6", "91.2"], ["0", "protective credit", "-10"],
      ["6.8", "x 1.3", "8.84"]]);
  });

  test("a round whose two answers fall on either side of an event: the equation is of one answer, never one's depth "
    + "with the other's risk", async () => {
    drawn(SENT, calculated(SENT, [{ ...RUN_SCORES[0], cd: 17, r: 22.1 }, ...RUN_SCORES.slice(1)]));
    await ready();
    expect(total()).toBe("2 + 15 + 5 + 5 + 30= 57");
    expect(equation().map(([figure]) => figure)).toEqual(["17", "1.3", "22.1"]);
    expect(lines()[0].slice(1, 4)).toEqual(["17", "x 1.3", "22.1"]);
  });

  test("someone who has left is in the trace and not scored: said, for them and in their line", async () => {
    drawn(SENT, calculated(SENT, RUN_SCORES.slice(1)));
    await ready();
    expect(await calc().findByText("Ana Lima has left the organisation - not scored, so no risk and no HRS."))
      .toBeInTheDocument();
    expect(scores()).toEqual([]);
    expect(equation()).toEqual([["57", "the depth (CD)"]]);
    expect(lines()[0]).toEqual(["Ana Lima", "57", "left the organisation - not scored"]);
    expect(lines()[1]).toHaveLength(6);
  });

  test("nobody left in the run: no calculation", async () => {
    drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, []) }, [MESSAGES_READ()]: { body: [] } });
    await screen.findByText(/Nobody is left in this run - everyone it was sent to/);
    expect(screen.queryByRole("heading", { name: "The calculation" })).toBeNull();
  });

  test("the person chosen is no longer in the run: the others' lines alone", async () => {
    drawn(SENT, { [TRACE_READ()]: { body: trace(SENT, ALL.slice(1)) } });
    await waitFor(() => expect(lines()).toHaveLength(2));
    expect(panel().querySelector(".calc-steps")).toBeNull();
  });

  test.each([
    ["average", "The HRS is the average of all their campaigns, older ones counting less, so a mild one can lower it."],
    ["peak", "The HRS is the worst of all their campaigns, older ones counting less."],
    ["blend", "The HRS blends the worst and the average of all their campaigns, older ones counting less, so a mild one "
      + "can lower it."],
  ])("what the risk goes into, by the organisation's own mode: %s", async (mode, words) => {
    drawn(SENT, { [MODEL_READ("t1")]: { body: { ...MODEL, mode } } });
    await ready();
    expect((await calc().findByText(/^The HRS /)).textContent).toBe(words);
    expect(panel()).toHaveTextContent('The whole formula, with every weight: "How this score is calculated", in the menu.');
  });
});

// the fourteenth check's fig-2: the HRS is the floor then, and no mode's figure of the campaigns
test("the portal's floor holds the HRS: said, in the drawer's words, in place of what the mode does - for them alone",
  async () => {
    const floored = { ...RUN_SCORES[0], hrs_before: 25, band_before: "Moderate", hrs_now: 25, band_now: "Moderate",
      hrs_without_run: 25, run_share: 0, tier: 1, cd: 22.8, r: 22.8, risk_floor: 25.04 };
    const { risk_floor: _none, ...cy } = RUN_SCORES[2];                   // a server that does not say it yet
    const { user } = drawn(SENT, calculated(SENT, [floored, RUN_SCORES[1], cy]));
    await ready();
    const how = () => panel().querySelector(".calc-how").textContent;
    expect(scores()[1]).toEqual(["HRS now", "25.0", "Moderate"]);
    expect(how()).toBe("The remediation portal's baseline floor holds it at 25.0.");
    expect(panel().querySelectorAll(".calc-how")).toHaveLength(1);
    for (const name of ["Ben Okoro", "Cy Tran"]) {
      await user.click(calc().getByRole("button", { name }));
      expect(how()).toMatch(/^The HRS blends the worst and the average/);
    }
    const { container } = render(<ScoreExplanation explanation={explained({ risk_floor: 60, hrs: 60 })} />);
    expect(container).toHaveTextContent("the remediation portal's baseline floor holds it atHRS 60");
  });

describe("as it comes", () => {
  test("read on the trace's own poll - one round, one timer - and the points once", async () => {
    vi.useFakeTimers();
    const before = explainedRun(SENT, [UNTOUCHED]);
    const { server } = drawn(SENT, { [TRACE_READ()]: [{ body: trace(SENT, [traced(ANA)]) },
      { body: trace(SENT, [ANA_SENT]) }], [RUN_EXPLANATION_READ()]: [{ body: before }, { body: explainedRun(SENT) }] });
    await wait(0);
    expect(steps().map(([words]) => words)).toEqual(["Sent"]);
    expect(scores()[1]).toEqual(["HRS now", "20.2", "Low"]);
    await wait(POLL_MS);
    expect(steps()).toHaveLength(7);
    expect(equation()[2][0]).toBe("74.1");
    expect(scores()[1]).toEqual(["HRS now", "64.7", "High"]);
    await wait(POLL_MS * 3);
    expect(server.sent(TRACE_READ())).toHaveLength(5);
    expect(server.sent(RUN_EXPLANATION_READ())).toHaveLength(5);
    expect(server.sent(MODEL_READ("t1"))).toHaveLength(1);
  });

  test("a poll that brings nothing new changes nothing on the page", async () => {
    vi.useFakeTimers();
    const { server, container } = drawn();
    await wait(0);
    expect(scores()).toHaveLength(2);
    const changed = vi.fn();
    const watch = new MutationObserver(changed);
    watch.observe(container, { subtree: true, childList: true, attributes: true, characterData: true });
    await wait(POLL_MS * 4);
    watch.disconnect();
    expect(server.sent(RUN_EXPLANATION_READ())).toHaveLength(5);
    expect(changed).not.toHaveBeenCalled();
  });

  test("the scores cannot be read once: said, the last ones stay, and it is asked again by itself", async () => {
    vi.useFakeTimers();
    drawn(SENT, { [RUN_EXPLANATION_READ()]: [{ body: explainedRun(SENT) }, DOWN, { body: explainedRun(SENT) }] });
    await wait(POLL_MS);
    expect(panel()).toHaveTextContent("The scores could not be read just now: The database is down. They are asked "
      + "again by themselves.");
    expect(panel()).not.toHaveTextContent("in the menu");                    // in its place: nothing moves
    expect(calc().getByText("not up to date")).toBeInTheDocument();
    expect(scores()[1]).toEqual(["HRS now", "64.7", "High"]);
    await wait(POLL_MS);
    expect(panel()).not.toHaveTextContent("could not be read");
    expect(calc().getByText("live")).toBeInTheDocument();
  });

  test("the scores never read: the depth is worked out all the same, no risk is, and nobody is said to have left",
    async () => {
    vi.useFakeTimers();
    drawn(SENT, { [RUN_EXPLANATION_READ()]: DOWN });
    await wait(0);
    expect(total()).toBe("2 + 15 + 5 + 5 + 30= 57");
    expect(equation()).toEqual([["57", "the depth (CD)"]]);
    expect(scores()).toEqual([]);
    expect(panel()).toHaveTextContent("The scores could not be read just now: The database is down.");
    expect(panel()).not.toHaveTextContent("left the organisation");
    expect(lines()[0]).toEqual(["Ana Lima", "57", "", "", "", ""]);
  });

  test("the trace cannot be read any more: the calculation is not called live", async () => {
    vi.useFakeTimers();
    drawn(SENT, { [TRACE_READ()]: [{ body: trace(SENT, ALL) }, DOWN] });
    await wait(0);
    expect(calc().getByText("live")).toBeInTheDocument();
    await wait(POLL_MS);
    expect(calc().getByText("not up to date")).toBeInTheDocument();
    expect(steps()).toHaveLength(7);
  });

  test("the trace never read: it says what the calculation waits for", async () => {
    vi.useFakeTimers();
    drawn(SENT, { [TRACE_READ()]: DOWN });
    await wait(0);
    expect(panel()).toHaveTextContent("Nothing to work out: the trace above could not be read.");
  });

  test("a poll that is stopped: Try again asks for all of it again", async () => {
    vi.useFakeTimers();
    const no = { status: 403, body: { detail: "Not allowed." } };
    drawn(SENT, { [TRACE_READ()]: [{ body: trace(SENT, ALL) }, no, { body: trace(SENT, ALL) }],
      [RUN_EXPLANATION_READ()]: [{ body: explainedRun(SENT) }, no, { body: explainedRun(SENT) }] });
    await wait(POLL_MS);
    expect(panel()).toHaveTextContent("The scores could not be read: Not allowed.");
    act(() => calc().getByRole("button", { name: "Try again" }).click());
    await wait(0);
    expect(panel()).not.toHaveTextContent("could not be read");
    expect(calc().getByText("live")).toBeInTheDocument();
  });

  test("the points cannot be read: said, and Try again reads them", async () => {
    const { user, server } = drawn(SENT, { [MODEL_READ("t1")]: [DOWN, { body: MODEL }] });
    expect(await calc().findByText(/^The points each step gives could not be read: The database is down\./))
      .toBeInTheDocument();
    expect(panel().querySelector(".calc-steps")).toBeNull();
    await user.click(calc().getByRole("button", { name: "Try again" }));
    await ready();
    expect(panel()).not.toHaveTextContent("could not be read");
    expect(server.sent(MODEL_READ("t1"))).toHaveLength(2);
  });

  test("a run that has ended: read once, as it ended", async () => {
    vi.useFakeTimers();
    const { server } = drawn(HALTED);
    await wait(POLL_MS * 4);
    expect(server.sent(RUN_EXPLANATION_READ())).toHaveLength(1);
    expect(calc().getByText("as it ended")).toBeInTheDocument();
    expect(scores()[1]).toEqual(["HRS now", "64.7", "High"]);
  });
});
