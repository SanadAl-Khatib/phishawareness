// Phase 8, the fourth browser look's B4-7. Between 761 and 1180 px the top bar's actions take their own row under the
// view's name, from the content's left edge - and Campaign alerts' region, 360 px wide and held to the bell's right
// edge, started left of the window (x = -14 at 761-1080 px, over the folded rail: cut, its words at x = 1). At 1180 px
// or less the row holds it, as at a phone's width: it hangs from the row's foot, from the row's left edge - never left
// of the content, never over the rail, never over a control of the bar; at 760 px or less it still spans the row (that
// rule comes after, and wins). Since the fifth look's B5-1 that is the rule of every width - above 1180 px too, where
// the region hung from the bell's own box and lay over Recompute when a super administrator's actions wrap onto a
// second line (AlertsUnderActions.test.jsx): no rule of 1180 px or less changes it.
// jsdom draws no layout: the stylesheet's rules are read (src/test/css.js).
import { describe, expect, test } from "vitest";
import { css, declsOf, media, outside } from "../test/css.js";

const MID = "(max-width: 1180px)";
const PHONE_POP = /\.alerts-pop \{\s*left:\s*0;\s*right:\s*0;\s*width:\s*auto;\s*\}/;

describe("Campaign alerts' region where the actions have their own row (B4-7)", () => {
  // changed on purpose (B5-1): the rule of every width now holds it - no rule of 1180 px or less changes it
  test("at 1180 px or less it hangs from the actions' row, from its left edge", () => {
    expect(declsOf(outside(), ".topbar .actions")).toMatch(/position:\s*relative/);
    expect(declsOf(outside(), ".alerts-pop")).toMatch(/left:\s*0;/);
    const mid = media(MID);
    expect(declsOf(mid, ".alerts")).toBe("");
    expect(declsOf(mid, ".alerts-pop")).toBe("");
  });

  test("... under the row's foot, its width as everywhere - never wider than the screen", () => {
    const base = declsOf(outside(), ".alerts-pop");
    expect(base).toMatch(/top:\s*calc\(100% \+ 6px\)/);
    expect(base).toMatch(/width:\s*min\(360px,\s*calc\(100vw - 32px\)\)/);
    expect(declsOf(media(MID), ".alerts-pop")).not.toMatch(/top|width|position/);
  });

  // changed on purpose (B5-1): after the rule of every width, which holds what the 1180 px rule held
  test("at 760 px or less it still spans the row: that rule comes after, and wins", () => {
    const every = css.search(/\.alerts-pop \{\s*position:\s*absolute;\s*left:\s*0;/);
    const phone = css.search(PHONE_POP);
    expect(every).toBeGreaterThan(-1);
    expect(phone).toBeGreaterThan(every);
  });

  // changed on purpose (B5-1): held to the bell's own box above 1180 px, it lay over Recompute where a super
  // administrator's actions wrap onto a second line - the row holds it there too
  test("above 1180 px the row holds it too - no longer the bell's own box", () => {
    expect(declsOf(outside(), ".alerts")).not.toMatch(/position:\s*relative/);
    expect(declsOf(outside(), ".alerts-pop")).not.toMatch(/right:\s*0/);
  });
});
