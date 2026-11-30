// Phase 8's fix round, A-4 (the accessibility review of chat 53): in a Windows contrast theme (forced colours) the
// browser drops the command palette's active option's fill and shadow - its only marks - so the option the arrows
// chose, the one Enter opens, looked as every other (the field keeps the real focus). It is filled in system colours,
// B3-2b's way (never an outline: the focus ring's own mark). The forced-colours rule comes AFTER the option's own rule:
// a media query adds no weight, so the base rule written later would win. jsdom has no forced colours: the rules are
// read, as forcedColors.test.js reads its own.
import { expect, test } from "vitest";
import { css, declsOf, media, mediaAt } from "./test/css.js";

test("the palette's active option is filled in system colours in a contrast theme - after its own rule (A-4)", () => {
  const rule = declsOf(media("(forced-colors: active)"), ".palette-option.active");
  expect(rule).toMatch(/(?:^|[;\s])background:\s*Highlight;/);
  expect(rule).toMatch(/(?:^|[;\s])color:\s*HighlightText;/);
  expect(rule).not.toMatch(/outline/);
  const base = css.indexOf(".palette-option.active {");                       // its own rule: the first
  const forced = css.indexOf(".palette-option.active {", base + 1);           // ... then the contrast theme's
  expect(base).toBeGreaterThan(-1);
  expect(forced).toBeGreaterThan(base);
  expect(mediaAt("(forced-colors: active)").some((at) => at > base && at < forced)).toBe(true);
});
