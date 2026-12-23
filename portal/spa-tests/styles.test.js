// The portal's colours (WCAG 1.4.3 text >= 4.5:1) - computed from the page's style sheet
// itself, so a later change that breaks them fails here. The real browser
// check confirms the computed colours.
import { CSS } from "./harness.js";
import { PALETTES, ROOT, colour } from "./cascade.js";

// a token's colour in a palette (Phase 8, item 2: every check here holds in both)
const token = (name, palette) => {
  const value = colour(`var(--${name})`, palette);
  if (!/^#[0-9a-fA-F]{6}$/.test(value || "")) throw new Error(`no --${name} colour`);
  return value;
};
const PALETTE_NAMES = Object.keys(PALETTES);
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
  test.each(PALETTE_NAMES)("its text has the page's text colour (%s)", (name) => {
    expect(rule("dialog")).toMatch(/color:\s*var\(--text\)/);
    expect(rule(".card")).toMatch(/background:\s*var\(--card\)/);
    expect(ratio(token("text", PALETTES[name]), token("card", PALETTES[name]))).toBeGreaterThanOrEqual(4.5);
  });

  test.each(PALETTE_NAMES)("a problem said inside it is readable and its region never leaves the page (review B1; %s)", (name) => {
    expect(rule("#still-err")).toMatch(/color:\s*var\(--bad\)/);
    expect(ratio(token("bad", PALETTES[name]), token("card", PALETTES[name]))).toBeGreaterThanOrEqual(4.5);
    expect(rule("#still-err:empty")).not.toMatch(/display/);
    expect(CSS).not.toMatch(/#still-err[^{]*\{[^}]*display:\s*none/);
  });

  test("the page behind it is shaded while it is open", () => {
    // a colour token since Phase 8, item 2 - since RC12 a shade of each palette's own, the console's --scrim (N1060)
    expect(rule("dialog::backdrop")).toMatch(/background:\s*var\(--backdrop\)/);
    expect(ROOT["--backdrop"]).toMatch(/^rgba\(8,\s*13,\s*18,\s*\.62\)$/);
    expect(PALETTES.light["--backdrop"]).toMatch(/^rgba\(21,\s*36,\s*44,\s*\.32\)$/);
  });
});

// Phase 6c: the QR code of two-step sign-in is an svg with only a viewBox -
// without a size of its own it fills the card's width.
test("the QR code has a size of its own", () => {
  expect(rule(".qr")).toMatch(/width:\s*200px/);
  expect(rule(".qr")).toMatch(/height:\s*200px/);
});

// 6c review A1 + A2 (FX12; WCAG 1.4.10 - a 320 px wide screen needs no sideways
// scroll): an address is one word no line breaks, and a recovery code broken
// in two is misread.
describe("at 320 px wide (6c review FX12)", () => {
  test("the reset dialog is never wider than the screen - its own max-width replaced the browser's limit", () => {
    expect(rule("#reset-dlg")).toMatch(/max-width:\s*min\(480px,\s*calc\(100% - 2em\)\)/);
  });

  test("sr-only: heard, not seen - nothing of it on screen (6c review A3)", () => {
    const r = rule(".sr-only");
    for (const decl of [/position:\s*absolute/, /width:\s*1px/, /height:\s*1px/, /overflow:\s*hidden/,
                        /clip:\s*rect\(0,?\s*0,?\s*0,?\s*0\)/, /white-space:\s*nowrap/]) expect(r).toMatch(decl);
  });

  test("a row of page tabs wraps on a phone rather than widen the page (6c browser check)", () => {
    // seven admin tabs in one row made the page 682 px wide at 320 px: a phone then widens its
    // layout viewport, and the reset dialog (fixed, max 100% - 30px) is centred off the screen
    expect(rule(".tabs")).toMatch(/flex-wrap:\s*wrap/);
    // ... and so did the top bar: the account's address and the sign-in's end beside the name - since Phase 8
    // the rail's account block; on a phone the rail is a fixed drawer never wider than the screen (item 8), and
    // the address breaks anywhere
    expect(CSS).toMatch(/@media\(max-width:760px\)\{[^@]*\n {2}\.rail\{position:fixed;[^}]*width:min\(280px,85vw\)/);
    expect(rule(".account #who")).toMatch(/overflow-wrap:\s*anywhere/);
  });

  test("the 7a dialogs are never wider than the screen; a row's words break and its button wraps (Phase 7a)", () => {
    // Forget's dialog too (Gate 2 C3): its device line breaks rather than push it past the screen
    expect(rule("#confirm-dlg,#wasnt-dlg,#review-dlg,#forget-dlg"))
      .toMatch(/max-width:\s*min\(480px,\s*calc\(100% - 2em\)\)/);
    expect(rule("#confirm-dlg h2,#confirm-dlg p,#wasnt-dlg h2,#wasnt-dlg p,#wasnt-dlg li,#review-dlg h2,"
      + "#review-dlg p,#forget-dlg h2,#forget-dlg p,#forget-dlg li")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule(".sec-item")).toMatch(/flex-wrap:\s*wrap/);
    expect(rule(".sec-what")).toMatch(/overflow-wrap:\s*anywhere/);
    expect(rule(".sec-what")).toMatch(/min-width:\s*0/);
  });

  test("a long address breaks rather than push its box past the screen", () => {
    expect(rule("#reset-dlg h2,#reset-dlg p")).toMatch(/overflow-wrap:\s*anywhere/);
    // since B2-7 break-word: only where it must - a table keeps it whole and scrolls in its box (addresses.test.js)
    expect(rule(".addr")).toMatch(/overflow-wrap:\s*break-word/);
  });

  test("a wide table scrolls inside its own box rather than widen the page (7a browser check, D3)", () => {
    // the Activity list's "What happened" table made the page 426 px wide at 320 px, and the
    // "Mark reviewed" dialog was then centred off the screen - as the tabs were in 6c's check
    expect(rule(".table-scroll")).toMatch(/overflow-x:\s*auto/);
  });

  test("a recovery code is never broken, and the columns are as wide as one - one column on a phone", () => {
    expect(rule(".codes code")).toMatch(/white-space:\s*nowrap/);
    expect(rule("ul.codes")).toMatch(/grid-template-columns:\s*repeat\(auto-fill,\s*minmax\(12em,\s*1fr\)\)/);
  });
});

// chat 77 (N3886): the second row of the overview's tiles touched the card under it
test("the card under the overview's tiles stands as far from them as cards stand from each other", () => {
  const between = CSS.match(/\n\.card\{[^}]*margin-bottom:(\d+px)/)[1];
  expect(CSS).toContain(`.grid + .card{margin-top:${between}}`);
});
