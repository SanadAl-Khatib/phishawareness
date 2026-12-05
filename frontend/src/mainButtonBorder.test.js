// Phase 8, the fourth browser look's B4-10 (the console's part). In a contrast theme (Windows' forced colours) the
// browser replaces a button's fill with the system's and keeps its words - and the console's main buttons had no
// border (`border: 0`): "Sign in again" on the sign-in cards was drawn as bare bold text on the page's white, no shape
// to see that it is a button. Each main button carries a 1 px transparent border: invisible in the palettes, it is
// drawn in the system's colour in a contrast theme. Every way the console writes a main button (mainButton.test.js's
// list), at rest, hovered and disabled. Read with the real styles.css in jsdom (its getComputedStyle weighs selectors
// as browsers do; ":hover" is read as a class of the same weight).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, beforeEach, describe, expect, test } from "vitest";

const HOVERED = "is-hovered";
const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8").replace(/:hover\b/g, `.${HOVERED}`);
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
const edge = (el) => {
  const style = getComputedStyle(el);
  return Object.fromEntries(["top", "right", "bottom", "left"].flatMap((side) => ["style", "width", "color"]
    .map((p) => [`${side}-${p}`, style.getPropertyValue(`border-${side}-${p}`)])));
};
// transparent as jsdom computes it: no colour, alpha 0
const SHAPE = Object.fromEntries(["top", "right", "bottom", "left"].flatMap((side) => [
  [`${side}-style`, "solid"], [`${side}-width`, "1px"], [`${side}-color`, "rgba(0, 0, 0, 0)"]]));
const KINDS = ["btn btn-primary", "btn btn-xs btn-primary", "btn-primary btn-sm", "primary-btn"];

describe.each(KINDS)('a main button, "%s", keeps a shape in a contrast theme (B4-10)', (kind) => {
  test("a 1 px transparent border all round - the system's colour draws it there", () => {
    expect(edge(button(kind))).toEqual(SHAPE);
  });

  test("... hovered and disabled too", () => {
    expect(edge(button(`${kind} ${HOVERED}`))).toEqual(SHAPE);
    expect(edge(button(kind, { disabled: true }))).toEqual(SHAPE);
  });
});
