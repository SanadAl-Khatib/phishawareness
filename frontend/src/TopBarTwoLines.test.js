// Phase 8, C12's own find (C-LAST-1; WCAG 2.4.11): above 1180 px the top bar holds the view's name and the actions in
// one row, and the actions wrap onto a second line where they do not fit - a super administrator's (Search, Campaign
// alerts, the organisation picker with Open, Export, Recompute, "Signed in until") at 1181 to about 1400 px, as the
// fifth browser look found (B5-1). The bar is then about 103 px tall (its padding 14 + a line of buttons 33 + the gap
// 8 + 33 + 14 + its border 1), and the content's controls kept the margin of a one-row bar (88 px: about 71 px and 17 px
// of air) - a control the keyboard scrolled up into view stopped about 15 px under the bar's foot, partly hidden. Now
// the margin above 1180 px is the two-line bar's with the same air. jsdom has no layout: the sheet's rules are read (as
// fr1Look.test.js reads them).
import { describe, expect, test } from "vitest";
import { declsOf, outside } from "./test/css.js";

const FOCUSABLES = [".main a[href]", ".main button", ".main input", ".main select", ".main textarea", ".main [tabindex]"];
const TWO_LINES = 14 + 33 + 8 + 33 + 14 + 1;          // the bar with its actions on two lines, above 1180 px
const AIR = 88 - (14 + 42 + 14 + 1);                  // what the one-row margin kept above that bar (about 71 px)

describe("above 1180 px a control the keyboard reaches stops clear of the top bar on two lines too (C-LAST-1)", () => {
  test("each of the content's focusables keeps a margin of the two-line bar and the one-row margin's air", () => {
    for (const selector of FOCUSABLES) {
      const margin = Number(declsOf(outside(), selector).match(/scroll-margin-top:\s*(\d+)px/)?.[1] ?? NaN);
      expect(margin, selector).toBeGreaterThanOrEqual(TWO_LINES + AIR);
    }
  });
});
