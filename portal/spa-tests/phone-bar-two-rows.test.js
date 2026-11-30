// Phase 8, PB2 = N1140 (the user's answer of 30 Nov: "Two rows"): on a phone the bar is two rows - Menu, the mark and
// the portal's name on the first, the name cut with "..." where it does not fit; the sign-in's end on the second,
// always in sight (N1001). Before, signed in at 320-360 px the name did not fit beside Menu and took a row of its own:
// the bar was 103 px (Phase 8's third browser look). The name is cut for the eye only: its words are whole in the
// page, so a screen reader reads them whole; and the whole name stays in reach at 320 px with no hover - the open
// drawer's head shows it whole, on as many lines as it needs (N1216). jsdom has no layout: the rules are read from the
// style sheet, and the bar's height is the sum of the sheet's own numbers; the browser look measures what they draw.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const NAME = "Awareness & Remediation Portal";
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
// the rules a phone draws with: those outside every block and those of the blocks that hold at 320-760 px wide (the
// fold's block is for wider screens only)
const atPhone = () => {
  const heads = [...plain.matchAll(/@media([^{]*)\{/g)].map((m) => m[0])
    .filter((head) => !/min-width|prefers-reduced-motion|forced-colors|print/.test(head));
  return [...rules(outside()), ...heads.flatMap((head) => rules(block(head)))];
};
// a rule's declarations, those of every rule whose selectors include `selector` exactly
const decls = (list, selector) => list.filter(([sel]) => sel.includes(selector)).map(([, d]) => d).join(";");
const value = (d, prop) => {
  const found = [...d.matchAll(new RegExp(`(?:^|;)\\s*${prop}\\s*:\\s*([^;]+)`, "g"))];
  return found.length ? found[found.length - 1][1].trim() : null;
};
// a flex item's grow and basis, from the shorthand or the longhands
function flexOf(d) {
  const short = value(d, "flex");
  const [grow, , basis] = short ? short.split(/\s+/) : [];
  return { grow: Number(value(d, "flex-grow") ?? grow ?? 0), basis: value(d, "flex-basis") ?? basis ?? "auto" };
}
const px = (text) => Number(String(text).match(/^([\d.]+)px$/)[1]);

let server;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
async function onPhone() {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": { body: [] } });
  const page = loadPortal({ phone: true });
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return page;
}

describe("the first row: Menu, the mark and the portal's name (N1140)", () => {
  test("the name takes the rest of Menu's row - from no width of its own, so it never takes a row of its own", () => {
    // a wrapping flex row breaks where an item's own width does not fit: the name's own width was its whole length,
    // so beside Menu at 320-360 px it went onto a row of its own. From a basis of nothing it fits on Menu's row and
    // grows into what is left of it
    const name = decls(rules(block(PHONE)), ".phone-bar .name");
    const { grow, basis } = flexOf(name);
    expect(basis).toMatch(/^0(px|%)?$/);
    expect(grow).toBeGreaterThan(0);
    expect(value(name, "min-width")).toBe("0");
    expect(value(name, "white-space")).toBe("nowrap");                 // one line: never a second row inside it
    expect(name).not.toMatch(/overflow-wrap|word-break/);
  });

  test("where it does not fit it is cut with \"...\" - for the eye only", () => {
    const name = decls(rules(block(PHONE)), ".phone-bar .name");
    expect(value(name, "overflow")).toBe("hidden");
    expect(value(name, "text-overflow")).toBe("ellipsis");
  });

  test("a screen reader reads it whole: its words are whole in the page, in reach while the drawer is closed", async () => {
    await onPhone();
    const name = document.querySelector(".phone-bar .name");
    expect(name.textContent).toBe(NAME);
    expect(name.closest("[aria-hidden], [inert], [hidden]")).toBeNull();
    expect(name.hasAttribute("aria-label")).toBe(false);
  });
});

describe("the whole name stays in reach at 320 px, with no hover (N1216)", () => {
  test("Menu opens the drawer, whose head shows the name whole - in reach, while the bar is not", async () => {
    await onPhone();
    $("menuBtn").click();
    const head = $("rail").querySelector(".brand .name");
    expect(head.textContent).toBe(NAME);
    expect(head.closest("[aria-hidden], [inert], [hidden]")).toBeNull();
    expect(document.querySelector(".phone-bar").hasAttribute("inert")).toBe(true);
  });

  test("on a phone no rule cuts, clips or hides the drawer's head - it wraps the name onto as many lines as it needs", () => {
    const head = atPhone().filter(([sel]) => sel.some((s) => /(^|\s)\.brand(-copy)?(\s|$)|\.brand \.name$/.test(s)));
    expect(head.length).toBeGreaterThan(0);
    for (const [sel, d] of head) {
      expect(d, sel.join(",")).not.toMatch(/white-space:\s*nowrap|text-overflow|overflow(-x)?:\s*(hidden|clip)|display:\s*none|visibility:\s*hidden|clip:|position:\s*absolute/);
    }
  });
});

describe("the second row: the sign-in's end, always in sight (N1001)", () => {
  test("a row of its own under Menu's, never cut - a line too long for it wraps", () => {
    const line = decls(rules(block(PHONE)), ".until-bar");
    expect(value(line, "flex-basis")).toBe("100%");
    const all = atPhone().filter(([sel]) => sel.some((s) => /\.until-bar(?![\w-])|\.phone-bar(?![\w-])/.test(s)
      && !/:empty$|\.name$/.test(s)));
    for (const [sel, d] of all) expect(d, sel.join(",")).not.toMatch(/white-space:\s*nowrap|text-overflow|overflow(-x)?:\s*(hidden|clip)/);
  });
});

describe("two rows: the bar's height, and the band the main part's controls keep free above them", () => {
  // the bar's height from the sheet's own numbers: its padding, Menu's row (Menu's 44 px, the mark, the name's
  // line - the tallest), the gap between the rows, the sign-in's line, its edge
  function barHeight() {
    const phone = rules(block(PHONE));
    const bar = decls(phone, ".phone-bar");
    const [padTop, , padBottom = padTop] = value(bar, "padding").split(/\s+/).map(px);
    const rowGap = px(value(bar, "gap").split(/\s+/)[0]);
    const edge = px(value(bar, "border-bottom").split(/\s+/)[0]);
    const menu = px(value(decls(phone, ".menu-btn"), "min-height"));
    const mark = px(value(decls(rules(outside()), ".mark"), "height"));
    const body = decls(rules(outside()), "body");
    const name = px(value(decls(phone, ".phone-bar .name"), "font-size")) * Number(value(body, "line-height"));
    const until = decls(phone, ".until-bar");
    const line = px(value(until, "font-size")) * Number(value(until, "line-height"));
    return padTop + Math.max(menu, mark, name) + rowGap + line + padBottom + edge;
  }

  test("78 px: 6 + 44 (Menu's row) + 4 + 17 (the sign-in's line) + 6 + 1 - the user's two rows", () => {
    expect(Math.round(barHeight())).toBe(78);
  });

  test("each control of the main part keeps the bar and a little air free above it - not the old bar's 113 px band", () => {
    const margins = everyRule().filter(([sel, d]) => sel.includes("main button") && /scroll-margin-top/.test(d))
      .map(([, d]) => px(value(d, "scroll-margin-top")));
    expect(margins.length).toBeGreaterThan(0);
    for (const margin of margins) {
      expect(margin).toBeGreaterThanOrEqual(Math.ceil(barHeight()) + 4);      // the bar, and air below it
      expect(margin).toBeLessThanOrEqual(Math.ceil(barHeight()) + 16);        // never a band far below the bar
    }
  });
});
