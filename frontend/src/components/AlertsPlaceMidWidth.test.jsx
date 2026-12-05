// Phase 8, the fourth browser look's B4-7. Between 761 and 1180 px the top bar's actions take their own row under the
// view's name, from the content's left edge - and Campaign alerts' region, 360 px wide and held to the bell's right
// edge, started left of the window (x = -14 at 761-1080 px, over the folded rail: cut, its words at x = 1). At 1180 px
// or less the row holds it, as at a phone's width: it hangs from the row's foot, from the row's left edge - never left
// of the content, never over the rail, never over a control of the bar; at 760 px or less it still spans the row (that
// rule comes after, and wins). Above 1180 px the actions sit at the bar's right end and the region stays under the bell.
// jsdom draws no layout: the stylesheet's rules are read (src/test/css.js).
import { describe, expect, test } from "vitest";
import { css, declsOf, media, outside } from "../test/css.js";

const MID = "(max-width: 1180px)";
const MID_POP = /\.alerts-pop \{\s*left:\s*0;\s*right:\s*auto;\s*\}/;
const PHONE_POP = /\.alerts-pop \{\s*left:\s*0;\s*right:\s*0;\s*width:\s*auto;\s*\}/;

describe("Campaign alerts' region where the actions have their own row (B4-7)", () => {
  test("at 1180 px or less it hangs from the actions' row, from its left edge", () => {
    const mid = media(MID);
    expect(declsOf(mid, ".topbar .actions")).toMatch(/position:\s*relative/);
    expect(declsOf(mid, ".alerts")).toMatch(/position:\s*static/);
    expect(mid).toMatch(MID_POP);
  });

  test("... under the row's foot, its width as everywhere - never wider than the screen", () => {
    const base = declsOf(outside(), ".alerts-pop");
    expect(base).toMatch(/top:\s*calc\(100% \+ 6px\)/);
    expect(base).toMatch(/width:\s*min\(360px,\s*calc\(100vw - 32px\)\)/);
    expect(declsOf(media(MID), ".alerts-pop")).not.toMatch(/top|width|position/);
  });

  test("at 760 px or less it still spans the row: that rule comes after, and wins", () => {
    const mid = css.search(MID_POP);
    const phone = css.search(PHONE_POP);
    expect(mid).toBeGreaterThan(-1);
    expect(phone).toBeGreaterThan(mid);
  });

  test("above 1180 px it stays under the bell, held to its right edge", () => {
    expect(declsOf(outside(), ".alerts")).toMatch(/position:\s*relative/);
    expect(declsOf(outside(), ".alerts-pop")).toMatch(/right:\s*0/);
  });
});
