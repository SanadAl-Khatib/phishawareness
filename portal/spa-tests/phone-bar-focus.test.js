// Phase 8, N1124 (the manager's reading of RP12; the console's B3-1, measured in Chrome - N1121): on a phone the bar
// with "Menu" sticks at the top, and the page kept the bar's height free with `html{scroll-padding-top}` whenever it
// scrolled a control into view. But the bar's own Menu button lies inside that band, and so does all of the sticky
// bar: each time the focus came onto it - the drawer closed with "Close menu", Escape or the shade, or Shift+Tab out of
// the page - the browser scrolled the page towards its top to bring the button out of the band, and the person lost
// their place (the console measured 260 -> 0..2; with the padding at 0 nothing moved). So no rule sets a scroll
// padding: the page's own controls - only those in the main part, never the bar's, the drawer's or a dialog's - keep
// the bar's height above them as a scroll margin, on a phone only, where the bar is. The bar at its tallest was 103 px,
// measured in Chrome, signed in, at 320-360 px - the Menu row, the portal's name on a row of its own, the sign-in's
// line (Phase 8's third browser look); since N1140 (the user's two rows) the name is on Menu's row, cut where it does
// not fit, and the bar is two rows (phone-bar-two-rows.test.js). Since the code review's A-9 (N1132) the bar sticks
// only in a window at least 480 px tall, and the margin is kept only there: lower, the bar scrolls away with the page
// and covers nothing. jsdom has no layout: the rules are read from the style sheet; the browser check confirms what
// they do.
import { CSS } from "./harness.js";

// the bar's height at its tallest, two rows: 6 + 44 (Menu's row) + 4 + 17 (the sign-in's line) + 6 + 1 (its edge) px
const BAR_TALLEST = 78;
const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
function block(head) {
  const at = plain.indexOf(head);
  expect(at, head).toBeGreaterThan(-1);
  let depth = 0, i = at + head.length - 1;
  for (; i < plain.length; i += 1) {
    depth += plain[i] === "{" ? 1 : plain[i] === "}" ? -1 : 0;
    if (depth === 0) break;
  }
  return plain.slice(at + head.length, i);
}
const rules = (text) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].split(",").map((s) => s.trim()), m[2]]);
const outside = () => plain.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
// every rule of the sheet, those inside @media blocks too (a block's own head is not a rule)
const everyRule = () => rules(plain.replace(/@media[^{]*\{/g, "").replace(/@font-face\{[^}]*\}/g, ""));
const PHONE = "@media(max-width:760px){";
const TALL = "@media(max-width:760px) and (min-height:480px){";        // where the bar sticks (A-9, N1132)
// the kinds of control the page's main part draws that the keyboard reaches
const FOCUSABLE = ["a[href]", "button", "input", "select", "textarea", "iframe", "[tabindex]"];

describe("on a phone, the focus on the bar never moves the page (N1124)", () => {
  test("no rule sets a scroll padding - on the page, its root or its body, at any width", () => {
    const padded = everyRule().filter(([, d]) => /(^|;)\s*scroll-padding(-[a-z-]+)?\s*:/.test(d));
    expect(padded.map(([sel]) => sel.join(","))).toEqual([]);
  });

  test("each control of the main part keeps the bar's height above it - at least the bar at its tallest", () => {
    const phone = rules(block(TALL)).filter(([, d]) => /(^|;)\s*scroll-margin-top\s*:/.test(d));
    expect(phone.length).toBeGreaterThan(0);
    const named = phone.flatMap(([sel]) => sel);
    for (const kind of FOCUSABLE) expect(named, kind).toContain(`main ${kind}`);
    for (const [, d] of phone) {
      const margin = Number(d.match(/scroll-margin-top\s*:\s*(\d+)px/)[1]);
      expect(margin).toBeGreaterThanOrEqual(BAR_TALLEST + 4);       // the bar, and a little air below it
    }
  });

  test("only the main part's: never the bar's own controls, the drawer's or a dialog's - each of those is in view", () => {
    const margined = everyRule().filter(([, d]) => /(^|;)\s*scroll-margin(-[a-z-]+)?\s*:/.test(d)).flatMap(([sel]) => sel);
    expect(margined.length).toBeGreaterThan(0);
    for (const sel of margined) expect(sel, sel).toMatch(/^main\s/);
  });

  // the bar's band is the top one: the toasts' at the page's foot (N1752) is kept at every width - toasts-stay.test.js
  test("only on a phone: wider, no bar lies over the page", () => {
    expect(outside()).not.toMatch(/scroll-margin-top/);
    for (const head of ["@media(min-width:761px){", "@media(max-width:640px){"]) {
      expect(block(head)).not.toMatch(/scroll-margin-top/);
    }
  });

  test("and only while the bar sticks: a window too short for it keeps no band (A-9, N1132)", () => {
    expect(block(PHONE)).not.toMatch(/scroll-margin/);
  });
});
