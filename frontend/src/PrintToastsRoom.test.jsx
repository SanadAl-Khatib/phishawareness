// Phase 8, the fifth browser look's B5-2: while toasts are shown the content keeps their band's height free at its end
// (`.main::after`, B4-3 - Toasts.jsx writes `--toasts-room`) - and print hid the toasts but kept that room: a blank block
// of the band's height after the content on paper (179 px with three toasts, seen with the print rules applied on
// screen). Now the room is not printed either: with the toasts, the rail, the top bar and Campaign alerts, it is no
// part of the page's content (print.test.jsx has the rest). jsdom has no print media: the rules are read.
import { describe, expect, test } from "vitest";
import { declsOf, media } from "./test/css.js";

describe("the toasts' room is not printed (B5-2)", () => {
  test("print drops the room kept at the content's end, as it drops the toasts", () => {
    const print = media("print");
    expect(declsOf(print, ".main::after")).toMatch(/display:\s*none\s*!important/);
    expect(declsOf(print, ".main::after")).toBe(declsOf(print, ".toasts"));
  });
});
