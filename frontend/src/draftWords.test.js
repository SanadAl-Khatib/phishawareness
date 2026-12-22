// Phase 9c, R10-a: the words of a draft (draftWords.js) - what the AI provider view and a run's draft both say of one:
// why it is not ready, its cost and its time, and its red flags in one line. The key sitting of 20 December showed the
// flags joined as they came ("...change.; Urgency..." and a final ".."): a flag may end with a stop of its own or not,
// and the line reads the same.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, test } from "vitest";
import { FAILURES, NOT_READY, modelName, notReady, redFlagsLine, took, usd } from "./draftWords.js";
import * as view from "./components/AIProvider.jsx";
import { failureKinds } from "./test/aiProvider.js";

// the key sitting's finding 3: "Written by claude-sonnet-5-5" - a model is called by its name
describe("a model's name", () => {
  test.each([["claude-sonnet-5-5", "Claude Sonnet 5.5"], ["claude-opus-4-8", "Claude Opus 4.8"],
    ["claude-haiku-10-12", "Claude Haiku 10.12"],
    // a fallback may serve one of these (backend/app/ai/cost.py's prices), its version one number (F-c)
    ["claude-opus-5", "Claude Opus 5"], ["claude-sonnet-5", "Claude Sonnet 5"], ["claude-haiku-12", "Claude Haiku 12"]])("%s: %s", (id, name) => {
    expect(modelName(id)).toBe(name);
  });

  test.each(["claude-opus-", "claude-opus-5-", "claude-opus-20250514", "claude-haiku-4-5-20251001", "claude-opus-4-20250514", "claude-sonnet-5-5-latest",
    "my-claude-sonnet-5-5", "claude-Sonnet-5-5", "claude-5-5", "Claude", "<b>claude-sonnet-5-5</b>", ""])(
    "any other id is shown as it is: %s", (id) => {
      expect(modelName(id)).toBe(id);
    });
});

// every model the backend knows a price of - the ones offered and the ones a fallback may serve - has a name here
test("each model of the price table is called by its name", () => {
  const cost = readFileSync(resolve("..", "backend", "app", "ai", "cost.py"), "utf-8");
  const ids = [...cost.matchAll(/^ {4}"(claude-[^"]+)": Price\(/gm)].map((found) => found[1]);
  expect(ids).toContain("claude-sonnet-5");
  expect(ids.map(modelName).filter((name) => !/^Claude [A-Z][a-z]+ \d+(\.\d+)?$/.test(name))).toEqual([]);
});

describe("the red flags in one line", () => {
  const ELLIPSIS = String.fromCharCode(0x2026);
  const CJK_STOP = String.fromCharCode(0x3002);
  const WIDE_STOP = String.fromCharCode(0xff0e);
  test.each([
    ["none ends with a stop", ["An urgent deadline", "A generic greeting"]],
    ["each ends with a stop (the key sitting's)", ["An urgent deadline.", "A generic greeting."]],
    ["the first alone", ["An urgent deadline.", "A generic greeting"]],
    ["the last alone", ["An urgent deadline", "A generic greeting."]],
    ["more than one stop, a semicolon, a comma, spaces", ["An urgent deadline... ", " A generic greeting ;,."]],
    ["an ellipsis, a CJK stop, a full-width stop", [`An urgent deadline${ELLIPSIS}`,
      `A generic greeting${CJK_STOP}${WIDE_STOP}`]],
    ["empty ones among them", ["", "An urgent deadline.", " . ", "A generic greeting"]],
  ])("%s", (_, flags) => {
    expect(redFlagsLine(flags)).toBe("Its red flags: An urgent deadline; A generic greeting.");
  });

  test("a flag that ends with a question or an exclamation mark keeps it - no stop after it", () => {
    expect(redFlagsLine(["Why today?", "Act now!"])).toBe("Its red flags: Why today?; Act now!");
    expect(redFlagsLine(["Act now!", "Why today?"])).toBe("Its red flags: Act now!; Why today?");
  });

  test("a stop inside a flag is the flag's own", () => {
    expect(redFlagsLine(["A link to portal.example, not the staff portal."])).toBe(
      "Its red flags: A link to portal.example, not the staff portal.");
  });

  test("none, or none with words: no line", () => {
    expect(redFlagsLine([])).toBe("");
    expect(redFlagsLine([" ", "..."])).toBe("");
  });
});

describe("why a draft is not ready", () => {
  const FAILED = { stop_reason: "end_turn", refusal_category: null, error_kind: null };
  test.each([
    ["declined, with its category", { stop_reason: "refusal", refusal_category: "cyber" }, false,
      "Claude declined to write this draft (its category: cyber)."],
    ["declined, without one", { stop_reason: "refusal" }, false, "Claude declined to write this draft."],
    ["the output gate", { error_kind: "gate_emptied:subject" }, false,
      "The output gate refused Claude's draft (emptied:subject) - a draft it refuses is never shown or sent."],
    ["a stop", { stop_reason: "max_tokens", error_kind: "max_tokens" }, false, NOT_READY.max_tokens],
    ["a failed call", { stop_reason: null, error_kind: "network" }, false, FAILURES.network],
    ["a kind this console does not know", { error_kind: "new_kind" }, false, "Claude's draft was not ready."],
    ["the simulated provider's own", { error_kind: "gate_emptied:subject" }, true,
      "The simulated draft could not be made (gate_emptied:subject)."],
    ["the simulated provider's, no reason", {}, true, "The simulated draft could not be made."],
  ])("%s", (_, change, simulated, said) => {
    expect(notReady({ ...FAILED, ...change }, simulated)).toBe(said);
  });

  test("the failure kinds' sentences are errors.py's - and the AI provider view's own names for them stay", () => {
    expect(FAILURES).toEqual(failureKinds());
    expect(view.FAILURES).toBe(FAILURES);
    expect(view.NOT_READY).toBe(NOT_READY);
  });
});

test("a cost in millionths of a dollar, a time in milliseconds", () => {
  expect([usd(41_250), usd(7_140, 4), usd(0)]).toEqual(["$0.04", "$0.0071", "$0.00"]);
  expect([took(812), took(999), took(1000), took(14_250)]).toEqual(["812 ms", "999 ms", "1.0 s", "14.3 s"]);
});
