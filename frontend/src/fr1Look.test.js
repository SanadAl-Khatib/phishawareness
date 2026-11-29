// Phase 8, FR1 (the accessibility review RA, `review_findings_p8_c51_a11y.md`): what jsdom cannot lay out, read in
// the rules.
import { describe, expect, test } from "vitest";
import { css, declsOf, media, outside } from "./test/css.js";

// B3-1 (the third browser look, N1121): the band was the page's own `html { scroll-padding-top }` - and in Chrome it
// moved the page to its top whenever the focus moved onto something inside the sticky bar or the rail (260 -> 0..2,
// measured). Now each focusable thing of the CONTENT keeps the margin; nothing in the bar or the rail does.
const FOCUSABLES = [".main a[href]", ".main button", ".main input", ".main select", ".main textarea", ".main [tabindex]"];
const margins = (text) => FOCUSABLES.map(
  (sel) => Number(declsOf(text, sel).match(/scroll-margin-top:\s*(\d+)(px)?/)?.[1] ?? NaN));

describe("RA1 (WCAG 2.4.11): a control the keyboard reaches is never under the sticky top bar", () => {
  test("the page keeps no band of its own - no scroll-padding anywhere (B3-1)", () => {
    expect(css).not.toMatch(/scroll-padding/);
  });

  test("the content's focusables keep a margin as tall as the bar where it is sticky, none where it scrolls away",
    () => {
      for (const m of margins(outside())) expect(m).toBeGreaterThanOrEqual(84);              // one row, about 70 px
      for (const m of margins(media("(max-width: 1180px)"))) expect(m).toBeGreaterThanOrEqual(176);   // two rows
      for (const m of margins(media("(max-width: 760px)"))) expect(m).toBeGreaterThanOrEqual(216);    // the picker's
      for (const m of margins(media("(max-width: 680px)"))) expect(m).toBe(0);              // the bar is static there
    });

  test("only the content's: no rule gives a margin to anything outside it - the bar, the rail", () => {
    const given = [...css.matchAll(/([^{}@]+)\{[^{}]*scroll-margin[^{}]*\}/g)]
      .flatMap(([, sel]) => sel.split(",").map((s) => s.trim()));
    expect(given.length).toBeGreaterThan(0);
    expect(given.filter((sel) => !FOCUSABLES.includes(sel))).toEqual([]);
  });

  test("the narrowest rule is the last, so it wins", () => {
    const widths = [...css.matchAll(/@media \(max-width: (\d+)px\) \{[^{}]*\{\s*scroll-margin-top/g)]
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

// RC2 (the code-quality review): a rule inside an @media block loses to a LATER rule outside it with the same selector
// and property - the same specificity, so the later wins. The 680 px `.main` padding and B1-8's `.panel-head`
// `align-items` were such losers. No narrow-screen rule may lose so (the cascade's order, as RR10 pins Menu's).
test("RC2: no @media rule loses to a later base rule of the same selector and property", () => {
  const props = (decls) => [...decls.matchAll(/(?:^|;)\s*([a-z-]+)\s*:/g)].map((m) => m[1]);
  const mediaSpans = [];
  for (let at = css.indexOf("@media"); at !== -1; at = css.indexOf("@media", at + 1)) {
    let depth = 0;
    let i = css.indexOf("{", at);
    for (; i < css.length; i += 1) {
      if (css[i] === "{") depth += 1;
      else if (css[i] === "}" && (depth -= 1) === 0) break;
    }
    mediaSpans.push([at, i]);
  }
  const inMedia = (pos) => mediaSpans.some(([a, b]) => pos > a && pos < b);
  const rules = [...css.matchAll(/([^{}@]+)\{([^{}]*)\}/g)].flatMap((m) => m[1].split(",").map((sel) => ({
    sel: sel.trim(), props: props(m[2]), at: m.index, media: inMedia(m.index) })));
  const losers = [];
  for (const r of rules.filter((x) => x.media)) {
    for (const base of rules.filter((x) => !x.media && x.sel === r.sel && x.at > r.at)) {
      const both = r.props.filter((p) => base.props.includes(p));
      if (both.length) losers.push(`${r.sel} { ${both.join(", ")} }`);
    }
  }
  expect(losers).toEqual([]);
});

test("RC2: the two rules that lost are there - the 680 px gutter and the phone's panel head", () => {
  expect(declsOf(media("(max-width: 680px)"), ".main")).toMatch(/padding:\s*16px/);
  expect(declsOf(media("(max-width: 760px)"), ".panel-head")).toMatch(/align-items:\s*flex-start/);
});
