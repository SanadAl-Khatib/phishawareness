// The portal's colours (WCAG 1.4.3 text >= 4.5:1) - computed from styles.css
// itself, so a later change that breaks them fails here. The real browser
// check confirms the computed colours.
import { CSS } from "./harness.js";

const token = (name) => {
  const m = CSS.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`));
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
const rule = (selector) => {
  const m = CSS.match(new RegExp(`(^|\\n)${selector.replace(/[.*:]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no rule ${selector}`);
  return m[2];
};

describe('"Still there?" (a <dialog> styled as a card) - review A1', () => {
  // A dialog's own browser colours are CanvasText on Canvas (black on white):
  // on the card's dark background its text was near-black (~1.3:1).
  test("its text has the page's text colour", () => {
    expect(rule("dialog")).toMatch(/color:\s*var\(--text\)/);
    expect(rule(".card")).toMatch(/background:\s*var\(--card\)/);
    expect(ratio(token("text"), token("card"))).toBeGreaterThanOrEqual(4.5);
  });

  test("a problem said inside it is readable and its region never leaves the page (review B1)", () => {
    expect(rule("#still-err")).toMatch(/color:\s*var\(--bad\)/);
    expect(ratio(token("bad"), token("card"))).toBeGreaterThanOrEqual(4.5);
    expect(rule("#still-err:empty")).not.toMatch(/display/);
    expect(CSS).not.toMatch(/#still-err[^{]*\{[^}]*display:\s*none/);
  });

  test("the page behind it is shaded while it is open", () => {
    expect(rule("dialog::backdrop")).toMatch(/background:\s*rgba\(0,\s*0,\s*0,\s*\.6\)/);
  });
});

// Phase 6c: the QR code of two-step sign-in is an svg with only a viewBox -
// without a size of its own it fills the card's width.
test("the QR code has a size of its own", () => {
  expect(rule(".qr")).toMatch(/width:\s*200px/);
  expect(rule(".qr")).toMatch(/height:\s*200px/);
});
