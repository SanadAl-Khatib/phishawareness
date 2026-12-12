// Phase 8, the small re-review's A56-1 (the accessibility review's A-1, MEDIUM - WCAG 1.4.10), the console's part, with
// the manager's rule: the user's rule stays - no toast goes by itself - but toasts that stay, fixed at the window's foot,
// covered most of a short window (400 % zoom, a phone on its side: three toasts measured 163 px at 320 px, about 70 % of
// a window 228 px tall). In a window too short to show the page and the stack - under 480 px of height, the line the
// portal page's A-9 drew for its phone bar - the stack is in the page's flow at the content's end, not fixed over it,
// and the content keeps no room for it. jsdom has no layout: the sheet's rules are read (as reflow.test.js reads them).
import { describe, expect, test } from "vitest";
import { css, declsOf, media, mediaAt, rulesFor } from "./test/css.js";

const SHORT = "(max-height: 480px)";
const FOCUSABLE = [".main a[href]", ".main button", ".main input", ".main select", ".main textarea",
  ".main [tabindex]"];
const short = (selector) => declsOf(media(SHORT), selector);

describe("a window too short for the page and the stack: the toasts are in the page's flow (A56-1)", () => {
  test("under 480 px of height the stack is not fixed - it sits at the content's end, across the width", () => {
    expect(short(".toasts")).toMatch(/position:\s*static/);
    expect(short(".toasts")).toMatch(/width:\s*auto/);
    expect(short(".toasts")).toMatch(/max-width:\s*none/);
    expect(short(".toasts")).toMatch(/margin:\s*0 16px 16px/);
    expect(rulesFor(".toasts")).toMatch(/position:\s*fixed/);              // a window tall enough: as before
  });

  test("... and the content keeps no room for it: no band at its end, no margin at its controls' foot", () => {
    expect(short(".main::after")).toMatch(/height:\s*0/);
    for (const selector of FOCUSABLE) expect(short(selector), selector).toMatch(/scroll-margin-bottom:\s*0/);
  });

  test("the short window's rules come after the ones they replace - the stack's own and a phone's", () => {
    const [at] = mediaAt(SHORT);
    expect(at).toBeGreaterThan(css.indexOf(".toasts {"));
    expect(at).toBeGreaterThan(css.indexOf(".main::after {"));
    expect(at).toBeGreaterThan(css.indexOf(".toasts { left: 16px"));    // a phone's stack, across its width
  });
});
