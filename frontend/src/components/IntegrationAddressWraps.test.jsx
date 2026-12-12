// Phase 8, the fourth browser look's B4-8 (axe `scrollable-region-focusable`, serious, at 320 px): the GoPhish webhook's
// and the landing-page beacon's addresses scrolled sideways inside their code boxes (`.int-url code`: one line,
// `overflow-x: auto`) - 156 of about 750 px shown, in a box the keyboard could not reach: the rest out of reach but by
// Copy. The address wraps in its box instead: all of it in sight at every width, no box that scrolls, nothing for the
// keyboard to reach; Copy stays beside it. jsdom draws no layout: the stylesheet's rule is read (src/test/css.js).
import { describe, expect, test } from "vitest";
import { rulesFor } from "../test/css.js";

describe("Integration's addresses wrap in their boxes (B4-8)", () => {
  test("the address breaks where it must - all of it in sight at every width", () => {
    expect(rulesFor(".int-url code")).toMatch(/overflow-wrap:\s*anywhere/);
  });

  test("... in no box that scrolls sideways: nothing the keyboard must reach", () => {
    const rule = rulesFor(".int-url code");
    expect(rule).not.toMatch(/overflow(-x)?:\s*(auto|scroll)/);
    expect(rule).not.toMatch(/white-space:\s*nowrap/);
  });
});
