// Phase 8, the portal's accessibility review RP10: a field's placeholder had no colour of the sheet's own - each
// browser's grey, about 2.3 : 1 on the light field in WebKit's - and some say what a field means: "paste the generated
// token", "------" for a secret already set, the examples of the sign-in's and the forms' fields. Now it is drawn in
// the faint text colour, at least 4.5 : 1 against the field in both palettes (WCAG 1.4.3), at full strength (a
// browser lowers a placeholder's opacity of its own). jsdom draws nothing: the sheet's rules are read.
import { CSS } from "./harness.js";
import { PALETTES, colour, ratio } from "./cascade.js";

const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
const decls = (selector) => [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .filter((m) => m[1].split(",").map((s) => s.trim()).join(",") === selector).map((m) => m[2]).join(";");

test("a placeholder is drawn in the faint text colour, at full strength", () => {
  const rule = decls("::placeholder");
  expect(rule).toMatch(/(^|;)\s*color:\s*var\(--faint\)/);
  expect(rule).toMatch(/(^|;)\s*opacity:\s*1(;|$)/);
});

test("it can be read against the field in both palettes (at least 4.5 : 1)", () => {
  const field = decls("input,select,textarea").match(/background:\s*([^;]+)/)[1].trim();
  expect(field).toBe("var(--bg2)");
  for (const palette of Object.values(PALETTES)) {
    expect(ratio(colour("var(--faint)", palette), colour(field, palette))).toBeGreaterThanOrEqual(4.5);
  }
});
