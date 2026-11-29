// Phase 8, RA13 (the accessibility review): Windows' contrast themes (forced colours). The browser replaces the page's
// colours with the system's and drops box shadows, so what only a background or a shadow says would vanish: the
// theme switch's knob (on and off would look the same), the current section's marker in the sidebar, the trend's
// bars. Each gets a system colour of its own in the stylesheet's `forced-colors` block. jsdom has no forced colours:
// the rules are read, as reflow.test.js reads its own.
import { describe, expect, test } from "vitest";
import { declsOf, media } from "./test/css.js";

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

  test("the trend's bars are drawn - the latest apart from the rest, as its legend says", () => {
    expect(decl(".tr-bar", "background")).toBe("CanvasText");
    expect(decl(".tr-bar.is-current", "background")).toBe("Highlight");
    expect(decl(".tr-key.bars i", "background")).toBe("Highlight");
  });
});
