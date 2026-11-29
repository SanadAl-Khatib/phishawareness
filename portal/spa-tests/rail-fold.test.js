// Phase 8, item 7 (N705; N719, which replaced N708): the rail folds to a column of icons (76 px) and opens again.
// The fold button's name says what it will do - "Collapse sidebar", "Expand sidebar" - no toggle (no aria-pressed),
// and nothing is hidden from a screen reader, so not "expanded" (rail-folded.test.js). Folded, every word of the rail is clipped for the eye, never removed: each button keeps its
// name. A choice is kept in this browser (js/theme.js, before the first paint); with none, a screen 1080 px wide
// or narrower starts folded and follows the width. Below 760 px the rail is not folded at all (item 8's drawer).
import { CSS, employeePages, loadPortal, portalServer, screen, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const fold = () => document.documentElement.getAttribute("data-fold");
const pages = () => [...$("sideNav").querySelectorAll("button")];
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(options = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages() });
  page = loadPortal(options);
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

describe("the fold button (N708)", () => {
  test("says what it will do - \"Collapse sidebar\", then \"Expand sidebar\" - and the choice is kept", async () => {
    await employee({ narrow: false });
    const button = $("railToggle");
    expect([button.type, button.getAttribute("aria-label"), button.hasAttribute("aria-pressed"), fold()])
      .toEqual(["button", "Collapse sidebar", false, "0"]);
    expect(button.hasAttribute("aria-expanded")).toBe(false);
    button.click();
    expect([button.getAttribute("aria-label"), button.hasAttribute("aria-pressed"), fold()])
      .toEqual(["Expand sidebar", false, "1"]);
    expect(localStorage.getItem("portal_nav_collapsed")).toBe("1");
    button.click();
    expect([button.getAttribute("aria-label"), fold(), localStorage.getItem("portal_nav_collapsed")])
      .toEqual(["Collapse sidebar", "0", "0"]);
  });
});

describe("folded or open, before the first paint", () => {
  test("nothing chosen: 1080 px or narrower starts folded, a wider screen open - and the rail follows the width", async () => {
    await employee({ narrow: true });
    expect([fold(), $("railToggle").getAttribute("aria-label")]).toEqual(["1", "Expand sidebar"]);
    screen.change(false);
    expect([fold(), $("railToggle").getAttribute("aria-label")]).toEqual(["0", "Collapse sidebar"]);
    screen.change(true);
    expect(fold()).toBe("1");
  });

  test("a choice wins at any width, also when the width changes, and is there at the next visit", async () => {
    await employee({ narrow: true });
    $("railToggle").click();                                         // opened on a narrow screen
    expect(fold()).toBe("0");
    screen.change(false);
    screen.change(true);
    expect(fold()).toBe("0");
    unloadPortal({ sameTab: true });
    await employee({ narrow: true, sameTab: true });
    expect([fold(), $("railToggle").getAttribute("aria-label")]).toEqual(["0", "Collapse sidebar"]);
  });

  test("a kept value of another shape counts as none, and is removed", async () => {
    localStorage.setItem("portal_nav_collapsed", "yes");
    await employee({ narrow: false, sameTab: true });
    expect(fold()).toBe("0");
    expect(localStorage.getItem("portal_nav_collapsed")).toBeNull();
  });
});

describe("folded, every button keeps its name", () => {
  test("each page button is an icon and its words - the icon unseen by screen readers, the words its name", async () => {
    await employee({ narrow: true });
    expect(pages().map((b) => b.textContent.trim())).toEqual(
      ["My training", "Policies", "History", "Two-step sign-in", "Security"]);
    for (const b of pages()) {
      const svg = b.querySelector("svg");
      expect([svg.getAttribute("aria-hidden"), svg.getAttribute("focusable")]).toEqual(["true", "false"]);
      expect(b.querySelector(".label").textContent.length).toBeGreaterThan(0);
    }
    expect($("themeBtn").textContent.trim()).toBe("Dark mode");
    expect($("logoutBtn").textContent.trim()).toBe("Sign out");
  });

  test("the style sheet clips the folded rail's words - it never removes them - and only above 760 px", () => {
    const block = CSS.match(/@media\(min-width:761px\)\{([\s\S]*?)\n\}/);
    expect(block).not.toBeNull();
    const rules = block[1];
    expect(rules).toMatch(/html\[data-fold="1"\] \.shell\{grid-template-columns:76px minmax\(0,1fr\)\}/);
    const clipped = rules.match(/([^{}]*\.label[^{}]*)\{([^}]*)\}/);
    expect(clipped[1]).toContain('html[data-fold="1"]');
    expect(clipped[2]).toMatch(/position:absolute/);
    expect(clipped[2]).toMatch(/clip:rect\(0 0 0 0\)/);
    expect(rules).not.toMatch(/display:none/);
  });
});
