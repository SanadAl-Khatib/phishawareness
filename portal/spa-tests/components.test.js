// Phase 8, item 10b: the components' look, re-typed from Omar's design on our tokens - the numbers of the tiles and
// tables in Plex Mono with figures of one width (they line up), each risk badge drawn with its band's line beside
// its wash (the band is still its word: never colour alone), buttons that answer the pointer with the field
// edge, a field with the keyboard in it marked by a wash around it (its ring rules - FX36 - unchanged). Every colour
// is still a token of both palettes (palettes.test.js).
import { RULES } from "./cascade.js";

const decl = (selector, prop) => RULES.find((r) => r.selectors.join(",") === selector)?.decls[prop];

test("a tile's number and a table's figures line up: Plex Mono, figures of one width", () => {
  expect(decl(".stat .n", "font-family")).toBe("var(--mono)");
  expect(decl(".stat .n", "font-variant-numeric")).toBe("tabular-nums");
  expect(decl("td", "font-variant-numeric")).toBe("tabular-nums");
});

test.each([["Low", "low"], ["Moderate", "moderate"], ["High", "high"], ["Critical", "critical"]])(
  "a %s badge: its band's wash and line, and its word", (band, hue) => {
    expect(decl(`.badge.${band}`, "background")).toBe(`var(--${hue}-wash)`);
    expect(decl(`.badge.${band}`, "border-color")).toBe(`var(--${hue}-line)`);
  });

test("a button under the pointer: the field edge around it, the raised surface behind it", () => {
  expect(decl("button:hover,.btn:hover", "border-color")).toBe("var(--field-edge)");
  expect(decl("button:hover,.btn:hover", "background")).toBe("var(--card2)");
});

test("a text field with the keyboard in it: a wash around it, no ring to be seen, its edge in the brand colour", () => {
  expect(decl("input:focus,select:focus,textarea:focus", "box-shadow")).toBe("0 0 0 3px var(--accent-line)");
  // transparent: unseen in both palettes, drawn by a contrast theme (RP6, forced-colours.test.js)
  expect(decl("input:focus,select:focus,textarea:focus", "outline")).toBe("2px solid transparent");
  expect(decl("input:focus,select:focus,textarea:focus", "border-color")).toBe("var(--accent)");
});
