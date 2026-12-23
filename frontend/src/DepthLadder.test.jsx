// Phase 9c, CC-b (C8 - PLAN_PHASE9C_BUILD.md section 8; CP-17): the ladder's contract. The drawer's compromise-depth
// ladder (components/shared.jsx DepthLadder) lights a rung by words it looks for in the engine's reasons, so the two can
// drift: a reason worded anew in engine.py would leave its rung dark with no test red. Here each reason is the engine's
// own, read from backend/app/scoring/engine.py as text: every step of the depth lights its own rung and no other, a
// report and the breached password light none, each vector's rungs are the steps constants.py says it can reach, and
// typing and sending are alternatives. A campaign reported without engaging counts no step (F-c, R11-1). (The newer views - the drawer's explanation, a run's calculation - are drawn from
// the structured steps, not from these words.)
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { DepthLadder } from "./components/shared.jsx";
import { backend } from "./test/aiProvider.js";

// the rung of each step of the depth (constants.py CD_POINTS' keys)
const RUNG = { opened: "Open", clicked: "Click", dwell_over_threshold: "Dwell", field_focus: "Focus",
  typed_no_submit: "Type", submitted: "Submit", download: "Download", chatbot_turn: "Chatbot",
  chatbot_disclosure: "Disclose" };
const engine = () => backend("scoring", "engine.py");
const constants = () => backend("scoring", "constants.py");
// an f-string as the engine fills it: the threshold (constants.py), and some number of turns
const filled = (text) => text.replace("{C.DWELL_THRESHOLD_SECONDS}",
  /\nDWELL_THRESHOLD_SECONDS = (\d+)/.exec(constants())[1]).replace("{turns}", "3");
// every step the engine adds to a depth, with its words: add("<stage>", "<words>") and step("<stage>" or BREACHED, ...)
const steps = () => Object.fromEntries([
  ...engine().matchAll(/\n +add\("(\w+)",\s*f?"([^"]+)"\)/g),
  ...engine().matchAll(/\n +step\("?(\w+)"?, [^\n]*?, f?"([^"]+)"\)/g),
].map(([, stage, words]) => [stage, filled(words)]));
// the reasons beside them: what a report does, and nothing done
const otherReasons = () => [.../\n {4}# --- protective \/ reporting adjustments([\s\S]*?)\n {4}return CampaignScore\(/
  .exec(engine())[1].matchAll(/reasons(?:\.append\(| = \[)"([^"]+)"/g)].map(([, words]) => words);

function lit(vector, reasons) {
  const { unmount } = render(<DepthLadder vector={vector} reasons={reasons} depth={30} />);
  const rungs = within(screen.getByRole("list", { name: "Stages" })).getAllByRole("listitem");
  const read = { all: rungs.map((li) => li.textContent.split(",")[0]),
    reached: rungs.filter((li) => li.classList.contains("reached")).map((li) => li.textContent.split(",")[0]) };
  unmount();
  return read;
}

describe("the ladder and the engine's reasons", () => {
  test("every step of the depth has a reason, read from the engine", () => {
    const points = /\nCD_POINTS = \{([^}]*)\}/.exec(constants())[1];
    const stages = [...points.matchAll(/"(\w+)":/g)].map(([, stage]) => stage);
    expect(stages).toEqual(Object.keys(RUNG));
    expect(Object.keys(steps()).sort()).toEqual([...stages, "BREACHED"].sort());
  });

  test.each(Object.entries(RUNG))("%s: its reason lights %s, and no other rung", (stage, rung) => {
    expect(lit("mixed", [steps()[stage]]).reached).toEqual([rung]);
  });

  test("a breached password, a report and nothing done light none", () => {
    expect(otherReasons()).toHaveLength(3);
    for (const words of [steps().BREACHED, ...otherReasons()]) expect(lit("mixed", [words]).reached).toEqual([]);
  });

  // R11's browser run (F-c, R11-1): the engine puts its protective reason in the place of the steps' reasons, so for a
  // campaign opened and then reported the ladder said "Open, not reached" over an explanation with "opened the email
  // +2". The stages are not known from that reason, only that none counts - and the ladder says that
  const protective = () => /\n {4}if reported_without_engagement:\n {8}cd = 0\.0\n {8}reasons = \["([^"]+)"\]\n/
    .exec(engine())[1];
  const partial = () => /\n {4}elif reported:[^\n]*\n[^\n]*\n {8}reasons\.append\("([^"]+)"\)\n/.exec(engine())[1];
  const NOT_COUNTED = "Not counted: reported without engaging, so no step counts.";
  const drawn = (vector, reasons) => {
    const { unmount } = render(<DepthLadder vector={vector} reasons={reasons} depth={0} />);
    const said = { rungs: within(screen.getByRole("list", { name: "Stages" })).getAllByRole("listitem")
      .map((li) => li.textContent), why: screen.queryByText(NOT_COUNTED) !== null };
    unmount();
    return said;
  };

  test("a report without engaging: every rung unlit and \"not counted\", never \"not reached\" - and why", () => {
    expect(otherReasons()).toContain(protective());
    for (const vector of ["link_only", "credential_harvest", "attachment_download", "chatbot", "mixed"]) {
      const { rungs, why } = drawn(vector, [protective()]);
      expect(rungs).toEqual(lit(vector, [protective()]).all.map((rung) => `${rung}, not counted`));
      expect(lit(vector, [protective()]).reached).toEqual([]);
      expect(why).toBe(true);
    }
  });

  test("every other campaign as before: a report after engaging, a breached password, nothing done", () => {
    expect(otherReasons()).toContain(partial());
    expect(drawn("link_only", [steps().opened, steps().clicked, partial()]))
      .toEqual({ rungs: ["Open, reached", "Click, reached"], why: false });
    expect(drawn("link_only", [steps().opened])).toEqual({ rungs: ["Open, reached", "Click, not reached"], why: false });
    for (const words of [steps().BREACHED, ...otherReasons().filter((it) => it !== protective())]) {
      expect(drawn("link_only", [words])).toEqual({ rungs: ["Open, not reached", "Click, not reached"], why: false });
    }
  });

  test("a vector's rungs are the steps it can reach, in the engine's order", () => {
    const table = /\nVECTOR_REACHABLE_EVENTS = \{([\s\S]*?)\n\}/.exec(constants())[1];
    const vectors = [...table.matchAll(/"(\w+)": \[([^\]]*)\]/g)].map(([, vector, events]) => [vector,
      [...events.matchAll(/"(\w+)"/g)].map(([, stage]) => stage)]);
    expect(vectors.map(([vector]) => vector)).toEqual(["link_only", "credential_harvest", "attachment_download",
      "chatbot"]);
    for (const [vector, stages] of vectors) {
      expect(lit(vector, stages.map((s) => steps()[s])).all).toEqual(stages.map((s) => RUNG[s]));
      expect(lit(vector, stages.map((s) => steps()[s])).reached).toEqual(stages.map((s) => RUNG[s]));
    }
  });

  test("typing and sending are alternatives: the engine gives a reason for typing only when the form is not sent, so "
    + "the Type rung is dark once it is", () => {
    expect(engine()).toContain('\n    if "typed_no_submit" in types and '
      + 'C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:\n        add("typed_no_submit", ');
    expect(constants()).toContain('\nSCORES_ONLY_WITHOUT = {"typed_no_submit": "submitted"}\n');
    const before = [steps().clicked, steps().field_focus];
    expect(lit("credential_harvest", [...before, steps().typed_no_submit]).reached).toEqual(["Click", "Focus", "Type"]);
    expect(lit("credential_harvest", [...before, steps().submitted]).reached).toEqual(["Click", "Focus", "Submit"]);
  });
});
