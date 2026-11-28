// Phase 8, FR1 (the accessibility review RA, `review_findings_p8_c51_a11y.md`): what jsdom cannot lay out, read in
// the rules.
import { describe, expect, test } from "vitest";
import { css, declsOf, media, outside } from "./test/css.js";

const padding = (text) => Number(declsOf(text, "html").match(/scroll-padding-top:\s*(\d+)(px)?/)?.[1] ?? NaN);

describe("RA1 (WCAG 2.4.11): a control the keyboard reaches is never under the sticky top bar", () => {
  test("the page keeps a band as tall as the bar where it is sticky, none where it scrolls away", () => {
    expect(padding(outside())).toBeGreaterThanOrEqual(84);                 // one row, about 70 px
    expect(padding(media("(max-width: 1180px)"))).toBeGreaterThanOrEqual(176);   // two rows
    expect(padding(media("(max-width: 760px)"))).toBeGreaterThanOrEqual(216);    // and the picker's row
    expect(padding(media("(max-width: 680px)"))).toBe(0);                   // the bar is static there
  });

  test("the narrowest rule is the last, so it wins", () => {
    const widths = [...css.matchAll(/@media \(max-width: (\d+)px\) \{\s*html \{\s*scroll-padding-top/g)]
      .map((m) => Number(m[1]));
    expect(widths).toEqual([1180, 760, 680]);
  });
});
