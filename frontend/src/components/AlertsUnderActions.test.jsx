// Phase 8, the fifth browser look's B5-1 (B4-7's sibling above 1180 px): above 1180 px Campaign alerts' region hung from
// the bell's own box - and where a super administrator's actions wrap onto a second line (Search, Alerts, the
// organisation picker, Open, Export on the first; Recompute on a second - measured at 1181 and 1280 px), the open
// region lay over Recompute. Now the actions' row holds the region at EVERY width, as it did at 1180 px or less: it
// hangs from the row's foot - under every line of the actions, never over one of them - from the row's left edge, where
// Search and the bell are, and never wider than the row (never past the window's right edge where the row is short).
// At 760 px or less it still spans the row (that rule comes after, and wins). jsdom draws no layout: the stylesheet's
// rules are read (src/test/css.js).
import { describe, expect, test } from "vitest";
import { css, declsOf, media, outside } from "../test/css.js";

const PHONE_POP = /\.alerts-pop \{\s*left:\s*0;\s*right:\s*0;\s*width:\s*auto;\s*\}/;

describe("Campaign alerts' region hangs under the actions' row at every width (B5-1)", () => {
  test("the row holds it - not the bell's own box - above 1180 px too", () => {
    expect(declsOf(outside(), ".topbar .actions")).toMatch(/position:\s*relative/);
    expect(declsOf(outside(), ".alerts")).not.toMatch(/position:\s*(relative|absolute|fixed|sticky)/);
    const pop = declsOf(outside(), ".alerts-pop");
    expect(pop).toMatch(/position:\s*absolute/);
    expect(pop).toMatch(/top:\s*calc\(100% \+ 6px\)/);
  });

  test("from the row's left edge, never wider than the row", () => {
    const pop = declsOf(outside(), ".alerts-pop");
    expect(pop).toMatch(/left:\s*0;/);
    expect(pop).not.toMatch(/right:/);
    expect(pop).toMatch(/max-width:\s*100%/);
  });

  test("no narrower window's rule gives it back to the bell's box; at 760 px or less it spans the row, after the rule "
    + "of every width", () => {
    for (const query of ["(max-width: 1180px)", "(max-width: 760px)"]) {
      expect(declsOf(media(query), ".alerts")).not.toMatch(/position:\s*relative/);
    }
    expect(css.search(PHONE_POP)).toBeGreaterThan(css.search(/\.alerts-pop \{\s*position:\s*absolute/));
  });
});
