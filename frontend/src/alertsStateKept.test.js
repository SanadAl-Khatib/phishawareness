// Phase 8's fix round, A-5 (WCAG 4.1.3): Campaign alerts' state line is a status region (Announce: put in empty, its
// words a moment later - BD50-1). Hidden while empty, it came into the page WITH its words - "Checking campaigns...",
// "No submissions to review.", "Couldn't load campaigns: ..." - which a screen reader does not say as a rule. No rule
// hides it; empty, a block with no padding and no border takes no room.
import { expect, test } from "vitest";
import { css, rulesFor } from "./test/css.js";

test("no rule hides Campaign alerts' state line", () => {
  const hiding = [...css.matchAll(/([^{}@]+)\{([^{}]*)\}/g)]
    .filter(([, selector, decls]) => selector.includes(".alerts-state")
      && /display:\s*none|visibility:\s*hidden|content-visibility:\s*hidden/.test(decls));
  expect(hiding.map(([, selector]) => selector.trim())).toEqual([]);
});

test("empty, it takes no room: a block with no padding, border or height of its own", () => {
  const rules = rulesFor(".alerts-state");
  expect(rules).toMatch(/display:\s*block/);
  expect(rules).not.toMatch(/padding|border|height/);
});
