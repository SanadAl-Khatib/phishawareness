// Phase 8, RA13 (the accessibility review): Windows' contrast themes (forced colours). The browser replaces the page's
// colours with the system's and drops box shadows, so what only a background or a shadow says would vanish: the
// theme switch's knob (on and off would look the same), the current section's marker in the sidebar (and the open
// Account's, R1c2), the trend's bars. Each gets a system colour of its own in the stylesheet's `forced-colors` block. jsdom has no forced colours:
// the rules are read, as reflow.test.js reads its own.
import { describe, expect, test } from "vitest";
import { css, declsOf, media, mediaAt } from "./test/css.js";

const forced = media("(forced-colors: active)");
const decl = (selector, property) => {
  const found = declsOf(forced, selector).match(new RegExp(`(?:^|[;\\s])${property}:\\s*([^;]+);`));
  return found ? found[1].trim() : null;
};

describe("forced colours keep what a background or a shadow alone says (RA13)", () => {
  test("the switch's knob is drawn, and on and off differ", () => {
    expect(decl(".switch-knob", "background")).toBe("CanvasText");
    expect(decl('.theme-switch[aria-checked="true"] .switch-knob', "background")).toBe("Highlight");
  });

  test("the current section keeps a marker that is no shadow", () => {
    expect(decl(".tab.active", "border-left")).toBe("3px solid Highlight");
  });

  // R1c2 (T7, found in R1c): the open Account's own mark - a border's colour and its words' - is forced away by a
  // contrast theme, and an open Account looked as a closed one. It is marked as the open section is.
  test("the open Account keeps the same marker", () => {
    expect(decl(".ghost-btn.active", "border-left")).toBe("3px solid Highlight");
    // nothing undoes it: the block comes after the entry's own rule of the same weight (the later wins)
    expect(css.indexOf(".ghost-btn.active {")).toBeGreaterThan(-1);
    expect(mediaAt("(forced-colors: active)")[0]).toBeGreaterThan(css.indexOf(".ghost-btn.active {"));
  });

  test("the trend's bars are drawn - the latest apart from the rest, as its legend says", () => {
    expect(decl(".tr-bar", "background")).toBe("CanvasText");
    expect(decl(".tr-bar.is-current", "background")).toBe("Highlight");
    expect(decl(".tr-key.bars i", "background")).toBe("Highlight");
  });

  // B3-2 (the third browser look, N1122) and B3-2b (the manager's N1125): the range that is read lost its fill and its
  // shadow - it differed from the others by its weight alone. Its mark is a fill in system colours, which a contrast
  // theme keeps - never an outline: the focus ring is the outline every control has, and a focused pressed range must
  // not look like a focused one that is not pressed (with an outline for a mark, it did)
  test("Trends' pressed range is filled in system colours - its mark is no outline", () => {
    const pressed = '.trend-range button[aria-pressed="true"]';
    expect(decl(pressed, "background")).toBe("Highlight");
    expect(decl(pressed, "color")).toBe("HighlightText");
    expect(decl(pressed, "outline")).toBeNull();
    expect(declsOf(forced, `${pressed}:focus-visible`)).toBe("");
    // nothing undoes it: the block comes after the button's own rule of the same weight (the later wins), and no rule
    // turns forced colours off
    expect(mediaAt("(forced-colors: active)")[0]).toBeGreaterThan(css.indexOf(`${pressed} {`));
    expect(css.indexOf(`${pressed} {`)).toBeGreaterThan(-1);
    expect(css).not.toMatch(/forced-color-adjust/);
  });
});
