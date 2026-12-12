// Phase 8, the portal's accessibility review RP12: on a phone the bar with "Menu" - and since N1001 the sign-in's
// end - stays at the top of the screen while the page scrolls. A sticky box never leaves its containing block, and
// the bar's was its own header, which holds nothing else in flow: so the header itself sticks on a phone. A sticky
// box makes a stacking context, so the shade beside the open drawer moves into the header too - the drawer above the
// shade, the shade above the bar, all three above a toast as before. A control the keyboard reaches is never left
// under the bar: each of the page's controls keeps the bar's height free above it when it is scrolled into view
// (WCAG 2.4.11; N1124 - phone-bar-focus.test.js). All of it only while the window is tall enough for the bar (the code
// review's A-9, N1132: at least 480 px): lower - a phone on its side, a window zoomed to 400 % - the bar would cover a
// third of the window or more, and it scrolls away with the page, as the console's top bar does (WCAG 1.4.10). jsdom
// has no layout: the rules are read from the style sheet; the browser check confirms what they draw.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);     // the style sheet's tests ask nothing
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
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
const decls = (text, selector) => {
  const found = rules(text).filter(([sel]) => sel.includes(selector));
  expect(found.length, selector).toBeGreaterThan(0);
  return found.map(([, d]) => d).join(";");
};
const z = (text, selector) => Number(decls(text, selector).match(/z-index:\s*(\d+)/)[1]);
const outside = () => plain.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
// a phone - and a phone whose window is tall enough for the bar to stick (A-9, N1132)
const PHONE = "@media(max-width:760px){";
const TALL = "@media(max-width:760px) and (min-height:480px){";
// the bar at its tallest, two rows since N1140: 78 px - the portal's name on Menu's row, the sign-in's line under it
// (phone-bar-two-rows.test.js)
const BAR_TALLEST = 78;

describe("on a phone the bar stays at the top (RP12)", () => {
  test("the header itself sticks - the bar inside it could not", () => {
    const header = decls(block(TALL), "header.frame");
    expect(header).toMatch(/position:sticky/);
    expect(header).toMatch(/top:0/);
    expect(decls(block(PHONE), ".phone-bar")).not.toMatch(/position:\s*sticky/);
  });

  test("the shell is a column of blocks on a phone: the header sticks the whole page down, never stretched (B2-2)", () => {
    // a grid item sticks only inside its own grid area - the header's row, as tall as the header - so on a phone the
    // shell lays its parts out as blocks: the header as tall as its bar, its containing block the whole shell
    const shell = decls(block("@media(max-width:760px){"), ".shell");
    expect(shell).toMatch(/display:block/);
    expect(shell).not.toMatch(/grid-template-rows/);
  });

  test("the drawer, its shade and the bar share the header's stacking context, in that order, above a toast", () => {
    const phone = block(PHONE);
    expect(z(phone, ".rail")).toBeGreaterThan(z(phone, ".scrim"));
    // the toasts' stack (N1512: each toast stays until it is dismissed) - its z-index is the stack's
    expect(z(block(TALL), "header.frame")).toBeGreaterThan(z(outside(), ".toasts"));
    // a window too short for the bar: the header is in the flow and makes no stacking context - the drawer and its
    // shade stand above a toast by their own
    expect(z(phone, ".scrim")).toBeGreaterThan(z(outside(), ".toasts"));
  });

  test("no gap above a short page on a phone (B2-2 holds): nothing gives the header more height than its bar", () => {
    // B2-2: a grid handed the screen's free height to rows that said nothing - on the start page a 57 px bar sat in
    // a 222 px header, and the page moved up as its content came. In a column of blocks the free height falls below
    // the page, and the header is as tall as its bar while no rule gives it a height, a padding or a margin of its
    // own; the page starts right under it
    const phone = block(PHONE);
    expect(decls(phone, ".shell")).not.toMatch(/display:\s*(grid|flex)|height|grid-template-rows|align-content/);
    const all = [...rules(outside()), ...rules(phone), ...rules(block(TALL))];
    const header = all.filter(([sel]) => sel.some((s) => /(^|[\s>+~])(header(\.frame)?|\.frame)$/.test(s)));
    expect(header.length).toBeGreaterThan(0);
    for (const [sel, d] of header) {
      expect(d, sel.join(",")).not.toMatch(/(^|;)\s*((min-|max-)?height|margin(-top|-bottom)?|padding(-top|-bottom)?|flex(-grow)?):/);
    }
    for (const [sel, d] of all.filter(([s]) => s.some((one) => /(^|[\s>+~])main(\W|$)/.test(one)))) {
      expect(d, sel.join(",")).not.toMatch(/(^|;)\s*(margin|padding)(-top)?:/);
    }
  });

  test("a control scrolled into view is never left under the bar (WCAG 2.4.11)", () => {
    // the main part's controls keep the bar at its tallest free above them (a margin of theirs, never the page's
    // padding)
    const free = Number(decls(block(TALL), "main button").match(/scroll-margin-top:\s*(\d+)px/)[1]);
    expect(free).toBeGreaterThanOrEqual(BAR_TALLEST);
  });
});

describe("a window too short for the bar: it scrolls away with the page (the code review's A-9, N1132)", () => {
  test("a phone's block alone makes nothing stick and keeps no band above a control - only a tall window's does", () => {
    expect(block(PHONE)).not.toMatch(/position:\s*sticky|scroll-margin/);
    // nowhere else does the header stick
    const sticky = rules(plain.replace(/@media[^{]*\{/g, "")).filter(([sel, d]) => sel.includes("header.frame")
      && /position:\s*sticky/.test(d));
    expect(sticky).toHaveLength(1);
    expect(rules(block(TALL)).filter(([sel]) => sel.includes("header.frame"))).toHaveLength(1);
  });

  test("the line: above 400 % zoom and a phone on its side, at most a phone held upright, the bar a fifth or less", () => {
    expect(plain).toContain(TALL);
    const line = Number(TALL.match(/min-height:(\d+)px/)[1]);
    expect(line).toBeGreaterThan(225);          // a 1280 x 1024 screen at 400 %: about 320 x 225 CSS px (the console's FX23)
    expect(line).toBeGreaterThan(430);          // a phone on its side: 320-430 px tall
    expect(line).toBeLessThanOrEqual(568);      // a phone held upright: 568 px tall and more
    expect(BAR_TALLEST / line).toBeLessThanOrEqual(0.2);
  });
});

describe("the page", () => {
  test("the shade is in the header, after the drawer - and still closes it", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/history": { body: [] } });
    const page = loadPortal({ phone: true });
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    const header = document.querySelector("header");
    expect(header.contains($("scrim"))).toBe(true);
    expect($("rail").compareDocumentPosition($("scrim")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    $("menuBtn").click();
    expect($("scrim").hidden).toBe(false);
    $("scrim").click();
    expect(document.querySelector(".shell").classList.contains("drawer-open")).toBe(false);
    expect($("scrim").hidden).toBe(true);
  });
});
