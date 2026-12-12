// Phase 8, item 2 (decision 5, N710): the portal page has two palettes - the dark one in :root, the light one in
// the block that applies when <html> carries data-theme="light" - and every colour the page draws is one of their
// tokens, so both are checked here, computed from the page's style sheet itself (jsdom draws nothing; the browser check
// confirms). Text is 4.5:1 against what it sits on (WCAG 1.4.3); a field's edge and the focus ring 3:1 (1.4.11).
// A tint is a token too, computed as color-mix(in srgb) would (N710) - so its contrast is read here directly.
import { CSS, SOURCE } from "./harness.js";
import { LIGHT_BLOCK, PALETTES, ROOT, RULES, colour, ratio } from "./cascade.js";

const NAMES = Object.keys(PALETTES);
const hex = (value) => /^#[0-9a-f]{6}$/i.test(value || "");
// a token that holds a colour - a hex value, rgb(a) or hsl(a), alone or inside a value such as a shadow (RC12)
const holdsColour = (value) => /#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/i.test(value || "");
const on = (fg, bg, where) => ({ fg, bg, where });

// What sits on what - every pair of the page's style sheet that carries words.
const TEXT = [
  ...["bg", "bg2", "card", "card2"].map((bg) => on("text", bg, "text")),
  ...["bg", "card", "card2"].map((bg) => on("muted", bg, "labels, table heads, small print")),
  ...["bg", "card", "card2"].map((bg) => on("faint", bg, "quiet print")),
  ...["bg", "card", "card2"].map((bg) => on("accent", bg, "links, link-like buttons, a lesson's heading")),
  ...["bg", "bg2", "card", "card2"].map((bg) => on("bad", bg, "a problem said, a Retire button")),
  on("on-accent", "accent", "the main button"),
  on("on-accent", "accent-hover", "the main button under the pointer"),
  on("low", "low-wash", "a Low badge"),
  on("moderate", "moderate-wash", "a Moderate badge"),
  on("high", "high-wash", "a High badge"),
  on("critical-text", "critical-wash", "a Critical badge"),
  ...["accent", "low", "moderate", "critical-text", "muted"].map((fg) => on(fg, "card2", "a status badge")),
  ...["accent", "low", "moderate", "critical"].map((hue) => on("text", `${hue}-wash`, "a notice or a banner")),
];

describe("the two palettes (decision 5)", () => {
  test("the light block sets every colour :root sets - neither palette borrows a colour of the other", () => {
    const block = RULES.find((r) => r.selectors.includes(LIGHT_BLOCK));
    const colours = Object.keys(ROOT).filter((k) => holdsColour(ROOT[k]));
    expect(colours.length).toBeGreaterThan(20);
    expect(colours).toEqual(expect.arrayContaining(["--backdrop", "--shadow"]));     // not only the hex ones (RC12)
    expect(colours.filter((k) => !holdsColour(block && block.decls[k]))).toEqual([]);
  });

  test("the design's own values - the brand, the page, the text; the field edge both apps share (N710)", () => {
    const pick = (p) => ["--bg", "--card", "--text", "--accent", "--field-edge"].map((k) => PALETTES[p][k]);
    expect(pick("dark")).toEqual(["#080d12", "#0d141b", "#e6eef2", "#5fd3c4", "#4c6771"]);
    expect(pick("light")).toEqual(["#f1f3f4", "#fcfdfd", "#1a262d", "#0a5f67", "#889598"]);
  });

  test.each(NAMES)("%s: every text is 4.5:1 against what it sits on (WCAG 1.4.3)", (name) => {
    const p = PALETTES[name];
    const low = TEXT.map(({ fg, bg, where }) => [fg, bg, where, ratio(colour(`var(--${fg})`, p), colour(`var(--${bg})`, p))])
      .filter(([, , , r]) => !(r >= 4.5));
    expect(low).toEqual([]);
  });

  test.each(NAMES)("%s: a field's edge and the focus ring are 3:1 (WCAG 1.4.11)", (name) => {
    const p = PALETTES[name];
    const c = (token) => colour(`var(--${token})`, p);
    expect(ratio(c("field-edge"), c("bg2"))).toBeGreaterThanOrEqual(3);       // against the field's own fill
    for (const bg of ["bg", "card", "card2"]) expect(ratio(c("accent"), c(bg))).toBeGreaterThanOrEqual(3);
  });
});

describe("every colour is a token", () => {
  test("no colour is written outside the two palette blocks - not in a rule, a @media block or the page's markup", () => {
    const text = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    const blocks = [":root{", `${LIGHT_BLOCK}{`].map((head) => {
      const at = text.indexOf(head);
      return at < 0 ? "" : text.slice(at, text.indexOf("}", at) + 1);
    });
    const rest = blocks.reduce((t, b) => (b ? t.replace(b, "") : t), text);
    expect(rest.match(/#[0-9a-f]{3,8}\b|rgba?\(|hsla?\(/gi)).toBeNull();
    expect(SOURCE.match(/style="[^"]*(#[0-9a-f]{3,8}\b|rgba?\()[^"]*"/gi)).toBeNull();
  });

  test("no text is drawn in --critical: its readable form is --critical-text", () => {
    const inRules = RULES.flatMap((r) => Object.entries(r.decls).filter(([k, v]) => k === "color" && v === "var(--critical)")
      .map(() => r.selectors.join(",")));
    expect(inRules).toEqual([]);
    expect(SOURCE.match(/[^-]color:\s*var\(--critical\)/g)).toBeNull();
  });

  test("a text field, a list and a text area are drawn with the field edge, on the field's own fill", () => {
    const fields = RULES.find((r) => r.selectors.join(",") === "input,select,textarea");
    expect(fields.decls.border).toBe("1px solid var(--field-edge)");
    expect(fields.decls.background).toBe("var(--bg2)");
  });
});
