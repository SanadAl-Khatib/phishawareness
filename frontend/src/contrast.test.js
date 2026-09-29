// Colour contrast of the console's shared tokens (review FX12, WCAG 1.4.3 text
// >= 4.5:1, 1.4.11 focus ring >= 3:1) - computed from styles.css itself, so a
// later token change that breaks it fails here.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
const token = (name) => {
  const m = css.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`));
  if (!m) throw new Error(`no --${name} token`);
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
// color-mix(in srgb, <c> p%, <bg>) - the tinted backgrounds of banners and buttons
const mix = (c, p, bg) => "#" + rgb(c).map((v, i) => Math.round(v * p + rgb(bg)[i] * (1 - p))
  .toString(16).padStart(2, "0")).join("");
const rule = (selector) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no rule ${selector}`);
  return m[2];
};
const SURFACES = ["ink-900", "ink-800", "ink-750", "ink-700"];

describe("text contrast (WCAG 1.4.3)", () => {
  test.each(SURFACES)("faint text (labels, notes, table headers) on %s", (bg) => {
    expect(ratio(token("text-faint"), token(bg))).toBeGreaterThanOrEqual(4.5);
  });

  test.each(SURFACES)("error text on %s and on its own tints", (bg) => {
    const text = token("critical-text");
    expect(ratio(text, token(bg))).toBeGreaterThanOrEqual(4.5);
    for (const p of [0.08, 0.1, 0.18]) {                      // danger button, banner, hover
      expect(ratio(text, mix(token("critical"), p, token(bg)))).toBeGreaterThanOrEqual(4.5);
    }
  });

  test("error text, danger buttons and error banners use the readable error tone", () => {
    for (const sel of [".err", ".banner-error", ".btn-danger"]) {
      expect(rule(sel)).toMatch(/color:\s*var\(--critical-text\)/);
    }
  });

  test("primary buttons: dark text on a solid brand colour, no gradient behind the letters", () => {
    for (const sel of [".primary-btn", ".btn-primary"]) {
      expect(rule(sel)).not.toMatch(/gradient/);
      expect(rule(sel)).toMatch(/background:\s*var\(--brand\)/);
    }
    expect(ratio("#0a0e15", token("brand"))).toBeGreaterThanOrEqual(4.5);
  });
});

describe("focus indicator (WCAG 1.4.11)", () => {
  test("no field replaces the focus ring with the dim brand colour", () => {
    expect(css).not.toMatch(/outline:[^;]*var\(--brand-dim\)/);
  });

  test.each(SURFACES)("the focus ring stands out on %s", (bg) => {
    expect(ratio(token("brand"), token(bg))).toBeGreaterThanOrEqual(3);
  });
});
