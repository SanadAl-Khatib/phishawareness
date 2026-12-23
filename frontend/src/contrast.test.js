// Colour contrast of the console's tokens (review FX12; Phase 8, S3: both palettes) - WCAG 1.4.3 text >= 4.5:1,
// 1.4.11 the focus ring and a field's edge >= 3:1 - computed from styles.css itself, palette by palette, so a later
// token change that breaks one fails here.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
// A palette is the block of its own selector at a line start: `:root {` (dark, the default) and
// `[data-theme="light"] {` (S5 sets the attribute). Anything indented (inside an @media) is not a palette.
const OPENING = { dark: ":root", light: '[data-theme="light"]' };
const escape = (s) => s.replace(/[.*[\]"=()]/g, "\\$&");
const blockOf = (opening) => {
  const m = css.match(new RegExp(`(^|\\n)${escape(opening)}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no palette block ${opening}`);
  return m[2];
};
const token = (palette, name) => {
  const m = blockOf(OPENING[palette]).match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})\\b`));
  if (!m) throw new Error(`no --${name} in the ${palette} palette`);
  return m[1];
};
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const lum = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
// a tint over the surface it sits on, as N710 writes it: per channel round(surface + (colour - surface) * share),
// halves rounded up
const mix = (c, p, bg) => "#" + rgb(c).map((v, i) => Math.round(rgb(bg)[i] + (v - rgb(bg)[i]) * p)
  .toString(16).padStart(2, "0")).join("");
const rule = (selector) => {
  const m = css.match(new RegExp(`(^|\\n)${escape(selector)}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no rule ${selector}`);
  return m[2];
};
const varIn = (decls, property) => {
  const m = decls.match(new RegExp(`(^|[;{\\s])${property}:\\s*var\\(--([a-z0-9-]+)\\)`));
  if (!m) throw new Error(`no ${property}: var(--...) in ${decls}`);
  return m[2];
};
const SURFACES = ["ink-900", "ink-800", "ink-750", "ink-700"];
const PALETTES = ["dark", "light"];

describe.each(PALETTES)("the %s palette: text (WCAG 1.4.3)", (palette) => {
  const t = (name) => token(palette, name);

  test.each(["text", "text-dim", "text-faint"])("%s on every surface", (name) => {
    for (const bg of SURFACES) expect(ratio(t(name), t(bg)), `${name} on ${bg}`).toBeGreaterThanOrEqual(4.5);
  });

  test("error text on every surface and on its own tints", () => {
    for (const bg of SURFACES) expect(ratio(t("critical-text"), t(bg)), `on ${bg}`).toBeGreaterThanOrEqual(4.5);
    for (const tint of ["critical-chip", "error-fill", "danger-fill", "danger-fill-hover"]) {
      expect(ratio(t("critical-text"), t(tint)), `on --${tint}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  // a tinted box's words on its own tint: the chips of the four bands, the banners and the danger button
  test.each([".band-Low", ".band-Moderate", ".band-High", ".band-Critical", ".banner-error", ".banner-ok", ".btn-danger"])(
    "%s - its words on its own tint", (selector) => {
      const decls = rule(selector);
      expect(ratio(t(varIn(decls, "color")), t(varIn(decls, "background"))), selector).toBeGreaterThanOrEqual(4.5);
    });

  // N710: a tint is a token of the palette, written as color-mix(in srgb) would compute it - per channel
  // round(surface + (colour - surface) * share) - and its comment says which colour, share and surface
  test("every tint is its colour over its surface, as the comment beside it says", () => {
    const tints = [...blockOf(OPENING[palette]).matchAll(
      /--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6});\s*\/\* --([a-z0-9-]+) (\d+)% over --([a-z0-9-]+) \*\//g)];
    expect(tints.length).toBeGreaterThanOrEqual(22);
    for (const [, name, value, colour, share, surface] of tints) {
      expect(value.toLowerCase(), `--${name}`).toBe(mix(t(colour), Number(share) / 100, t(surface)));
    }
  });

  // RA16 (e): the brand colour is words too, not only the focus ring - links, "Forgot password?", the latest week's
  // tag in Trends, a secret shown once
  test("the brand colour as words, on every surface and on the latest week's row", () => {
    for (const sel of ["a", ".link-btn", ".trend-current-tag", ".int-reveal code"]) {
      expect(varIn(rule(sel), "color"), sel).toBe("brand");
    }
    for (const bg of [...SURFACES, "trend-row-now"]) {
      expect(ratio(t("brand"), t(bg)), `on --${bg}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  // ... and words stand on tints: a department's cell in its band's tint, the latest week's row, the scoring model
  // that is picked - each in the colour its own rule gives it (the page's --text where a rule gives none)
  test("words on the tints they stand on, each in its own rule's colour", () => {
    const colours = (selectors) => ["text", ...selectors.map((sel) => varIn(rule(sel), "color"))];
    const cell = colours([".heat-cell .meta", ".heat-cell .worst", ".heat-cell .worst.hot"]);
    for (const tint of ["low-heat", "moderate-heat", "high-heat", "critical-heat"]) {
      for (const words of cell) expect(ratio(t(words), t(tint)), `--${words} on --${tint}`).toBeGreaterThanOrEqual(4.5);
    }
    const row = colours([".trend-current-tag", ".trend-table .delta.up", ".trend-table .delta.down",
                         ".trend-table .delta.flat"]);
    for (const words of row) {
      expect(ratio(t(words), t("trend-row-now")), `--${words} on --trend-row-now`).toBeGreaterThanOrEqual(4.5);
    }
    for (const words of colours([".faint"])) {         // the picked model's name, and its description (.faint)
      expect(ratio(t(words), t("brand-pick")), `--${words} on --brand-pick`).toBeGreaterThanOrEqual(4.5);
    }
  });

  test("a filled button's words: primary buttons, the skip link, the ladder's reached rungs", () => {
    for (const sel of [".primary-btn", ".btn-primary", ".skip-link"]) {
      expect(varIn(rule(sel), "background"), sel).toBe("brand-solid");
      expect(varIn(rule(sel), "color"), sel).toBe("on-brand");
    }
    expect(ratio(t("on-brand"), t("brand-solid"))).toBeGreaterThanOrEqual(4.5);
    // TEAL (N1020): the hover is a token of the palette, its words at least as readable as at rest
    // (mainButton.test.js reads the cascade: a hovered main button keeps it)
    expect(ratio(t("on-brand"), t("brand-solid-hover")), "on the hover")
      .toBeGreaterThanOrEqual(ratio(t("on-brand"), t("brand-solid")));
    expect(varIn(rule(".rung.reached"), "color")).toBe("on-band");
    for (const band of ["low", "moderate", "high", "critical"]) {
      expect(ratio(t("on-band"), t(band)), `on ${band}`).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe.each(PALETTES)("the %s palette: what is not text (WCAG 1.4.11)", (palette) => {
  const t = (name) => token(palette, name);

  // FB1 B1-5: the Trends chart's bars are graphics a sighted reader needs (the table holds the numbers too)
  test("the trend's bars stand out from the panel - and the latest more than the rest", () => {
    const bar = ratio(t("trend-bar"), t("ink-800"));
    const now = ratio(t("trend-bar-now"), t("ink-800"));
    expect(bar, "a bar").toBeGreaterThanOrEqual(3);
    // most of a bar stands on the line's area fill: 3:1 there too (FR1, RA5)
    expect(ratio(t("trend-bar"), t("trend-area")), "a bar on the area").toBeGreaterThanOrEqual(3);
    expect(now, "the latest bar").toBeGreaterThanOrEqual(1.4 * bar);
  });

  test("the focus ring stands out on every surface", () => {
    for (const bg of SURFACES) expect(ratio(t("brand"), t(bg)), `on ${bg}`).toBeGreaterThanOrEqual(3);
  });

  test("a field's edge stands out against the field's own fill", () => {
    for (const sel of [".select, .input", ".form-field input, .form-field select", ".table select.inline"]) {
      const decls = rule(sel);
      const edge = decls.match(/border:\s*1px solid var\(--([a-z0-9-]+)\)/);
      expect(edge, `${sel}'s edge`).not.toBeNull();
      expect(ratio(t(edge[1]), t(varIn(decls, "background"))), sel).toBeGreaterThanOrEqual(3);
    }
  });
});

// TEAL (N1009, the user's answer 5 of 29 Nov): the main button is drawn the same in both apps - in the light palette
// deep teal with white words. The values are the portal's --accent, --on-accent and --accent-hover (portal.css;
// p8_shared_tokens.md "The main button"); the dark fill was the same already.
test.each([
  ["light", { "brand-solid": "#0a5f67", "on-brand": "#fcfdfd", "brand-solid-hover": "#0c5860" }],
  ["dark", { "brand-solid": "#5fd3c4", "brand-solid-hover": "#6fd6ca" }],
])("the %s palette's main button is the portal's", (palette, values) => {
  for (const [name, value] of Object.entries(values)) expect(token(palette, name), `--${name}`).toBe(value);
});

describe("every colour is a token of a palette", () => {
  // the stylesheet without its palette blocks - and the print sheet's, the light palette's own values again (F7: kept
  // the same as the light block by print.test.jsx; changed on purpose)
  const PRINTED = /@media print \{\s*:root, \[data-theme\] \{[^}]*\}/;
  const rest = () => Object.values(OPENING).reduce((s, opening) => s.replace(blockOf(opening), ""), css)
    .replace(PRINTED, "");

  test("no colour is written outside the palettes - no hex value, no rgb() / rgba()", () => {
    expect(rest().match(/:[^;{}]*#[0-9a-fA-F]{3,8}\b[^;{}]*/g)).toBeNull();
    expect(rest().match(/rgba?\([^)]*\)/g)).toBeNull();
  });

  test("no colour is mixed in the rules: every tint is a token (N710)", () => {
    expect(css.match(/color-mix\([^;]*/g)).toBeNull();
  });

  test("no token falls back to a colour of its own (a token that does not exist)", () => {
    expect(css.match(/var\(--[a-z0-9-]+,[^)]*\)/g)).toBeNull();
  });

  test("words are never in the raw critical colour - its readable tone is --critical-text", () => {
    expect(css.match(/(?<![-\w])color:\s*var\(--critical\)/g)).toBeNull();
    for (const sel of [".err", ".banner-error", ".btn-danger"]) expect(varIn(rule(sel), "color")).toBe("critical-text");
  });

  test("surfaces are flat: the meter's band ramp is the only gradient", () => {
    expect(rule(".meter")).toMatch(/linear-gradient\(/);
    expect(css.replace(rule(".meter"), "").match(/gradient\(/g)).toBeNull();
  });

  // FR1 (RA2, WCAG 1.4.3): a placeholder is some fields' only visible label, or their state ("(unchanged)") - drawn
  // in the browsers' own greys it fails 4.5:1 in the light palette. It takes a text token tested on every surface.
  test("placeholders are drawn in a tested text colour, at full strength", () => {
    const decls = rule("::placeholder");
    expect(varIn(decls, "color")).toBe("text-faint");
    expect(decls).toMatch(/opacity:\s*1;/);
  });

  test("no field replaces the focus ring with the dim brand colour", () => {
    expect(css).not.toMatch(/outline:[^;]*var\(--brand-dim\)/);
  });
});

// Chat 75, H-9: the documents' start page (docs/00_START_HERE.html) has colours of its own, and its headings, file names,
// badges and foot were as light as 2.4 : 1
test("the documents' start page: every text on what is behind it", () => {
  const page = readFileSync(join(process.cwd(), "..", "docs", "00_START_HERE.html"), "utf-8");
  const colour = (selector, property) => {
    const [, decls] = page.match(new RegExp(`\\n  ${escape(selector)}\\{([^}]*)\\}`));
    const hex = decls.match(new RegExp(`(?:^|;)${property}:(#[0-9a-f]{3,6})`))[1];
    return hex.length === 4 ? `#${[...hex.slice(1)].map((c) => c + c).join("")}` : hex;
  };
  const [body, card] = [colour("body", "background"), colour("a.card", "background")];
  const pairs = [["body", body], ["body", card], [".sub", body], ["h2", body], [".foot", body], [".d", card],
    [".t .file", card], [".path", colour(".path", "background")], [".tag", colour(".tag", "background")]];
  for (const [selector, behind] of pairs) {
    expect(ratio(colour(selector, "color"), behind), `${selector} on ${behind}`).toBeGreaterThanOrEqual(4.5);
  }
  // no other rule of the page gives a text its colour
  expect([...page.matchAll(/\n {2}([^{\n]+)(?=\{)[^}]*[;{]color:#/g)].map((found) => found[1]).sort())
    .toEqual([...new Set(pairs.map(([selector]) => selector))].sort());
});
