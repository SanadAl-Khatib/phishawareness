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

// RC1 (the code-quality review, MEDIUM): `.shell.nav-folded .label` clipped EVERY `.label` - the Overview's tiles lost
// their names at 761-1080 px, where the rail starts folded. No fold rule may reach outside the sidebar, nor may the
// phone's rules that size the sidebar's controls.
describe("RC1: the folded rail's rules reach only the sidebar", () => {
  const selectors = [...css.matchAll(/([^{}@]+)\{[^{}]*\}/g)].flatMap(([, sel]) => sel.split(",").map((x) => x.trim()));
  test("every rule of the fold selects inside the sidebar (or the shell's own columns)", () => {
    const fold = selectors.filter((sel) => sel.includes(".nav-folded"));
    expect(fold.length).toBeGreaterThan(5);
    expect(fold.filter((sel) => sel !== ".shell.nav-folded" && !sel.startsWith(".shell.nav-folded .sidebar "))).toEqual([]);
  });

  test("the phone's 44 px rule for the sections' tabs stays in the sidebar", () => {
    const phone = media("(max-width: 760px)");
    expect(declsOf(phone, ".tab")).toBe("");
    expect(declsOf(phone, ".sidebar .tab")).toMatch(/min-height:\s*44px/);
  });
});
