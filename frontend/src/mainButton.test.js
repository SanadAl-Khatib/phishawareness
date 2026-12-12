// TEAL (Phase 8, N1009 / N1020): a main button keeps its fill and its words in every state. Read with the real
// styles.css in jsdom, whose getComputedStyle weighs selectors by specificity as browsers do; jsdom has no pointer,
// so the sheet's ":hover" is read as a class of the same weight. Last night's S10 gave `.btn:hover` a background:
// at (0,2,0) it out-weighed `.btn-primary` (0,1,0), and a hovered "btn btn-primary" lost its fill - its words on
// --ink-750, 1.1 : 1 in the dark palette, and white on near-white with the light palette's deep teal.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, beforeEach, describe, expect, test } from "vitest";

const HOVERED = "is-hovered";
const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8")   // run from frontend/
  .replace(/:hover\b/g, `.${HOVERED}`);
let sheet;
beforeEach(() => {
  sheet = document.createElement("style");
  sheet.textContent = css;
  document.head.append(sheet);
});
afterEach(() => {
  sheet.remove();
  document.body.replaceChildren();
});

const button = (className, { disabled = false } = {}) => {
  const b = document.createElement("button");
  b.className = className;
  b.disabled = disabled;
  document.body.append(b);
  return b;
};
const look = (el) => {
  const style = getComputedStyle(el);
  return Object.fromEntries(["background", "color", "filter"].map((p) => [p, style.getPropertyValue(p)]));
};

// every way the console writes a main button (its components' className: "btn btn-primary", "btn btn-xs
// btn-primary", "btn-primary btn-sm", "primary-btn")
const KINDS = ["btn btn-primary", "btn btn-xs btn-primary", "btn-primary btn-sm", "primary-btn"];

describe.each(KINDS)('a main button, "%s"', (kind) => {
  test("at rest: the palette's main fill and its words", () => {
    expect(look(button(kind))).toMatchObject({ background: "var(--brand-solid)", color: "var(--on-brand)" });
  });

  test("hovered: the hover's own fill and the same words - a token, not a filter (the contrast test checks it)", () => {
    const hovered = look(button(`${kind} ${HOVERED}`));
    expect(hovered).toMatchObject({ background: "var(--brand-solid-hover)", color: "var(--on-brand)" });
    expect(hovered.filter).toMatch(/^(none)?$/);
  });

  test("disabled: the pointer over it changes nothing", () => {
    expect(look(button(`${kind} ${HOVERED}`, { disabled: true })))
      .toMatchObject({ background: "var(--brand-solid)", color: "var(--on-brand)" });
  });
});
