// Phase 8, the manager's call N719 (it replaces N708) with B2-6 and B2-3 (the second browser look): the folded rail.
// The fold button's name says what it will do - "Collapse sidebar" while the rail is open, "Expand sidebar" while it
// is folded - and so does its tooltip; it is no toggle (no aria-pressed), as the console's. Folded, a mouse user sees
// only icons: each page button and each control of "Your account" has a tooltip with its own name (never while the
// rail shows its words - open, or the phone's drawer). The folded page buttons fill the rail's width - they were 18 px
// wide, the marked page's tint a bracket round its icon.
import { CSS, employeePages, loadPortal, phone, portalServer, screen, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const fold = () => $("railToggle");
const named = () => [fold().getAttribute("aria-label"), fold().title];
// the rail's controls that show words beside an icon, and their tooltips
const tips = () => [...document.querySelectorAll("#sideNav button, #themeBtn, #logoutBtn")]
  .map((b) => [b.querySelector(".label").textContent.trim(), b.getAttribute("title")]);
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(options = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages() });
  const page = loadPortal(options);
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

test("the fold button says what it will do - and is no toggle", async () => {
  await employee({ narrow: false });
  expect(named()).toEqual(["Collapse sidebar", "Collapse sidebar"]);
  expect([fold().hasAttribute("aria-pressed"), fold().hasAttribute("aria-expanded")]).toEqual([false, false]);
  fold().click();
  expect(named()).toEqual(["Expand sidebar", "Expand sidebar"]);
  fold().click();
  expect(named()).toEqual(["Collapse sidebar", "Collapse sidebar"]);
  screen.change(true);                                                  // folded by the width, nothing chosen
  expect(named()).toEqual(["Collapse sidebar", "Collapse sidebar"]);   // a choice was made: it stays open
  unloadPortal();
  await employee({ narrow: true });
  expect(named()).toEqual(["Expand sidebar", "Expand sidebar"]);       // folded by itself at 1080 px
});

test("folded, each page button and account control has its own name as a tooltip; open, none", async () => {
  await employee({ narrow: true });
  expect(tips()).toEqual([["My training", "My training"], ["Policies", "Policies"], ["History", "History"],
                          ["Two-step sign-in", "Two-step sign-in"], ["Security", "Security"],
                          ["Dark mode", "Dark mode"], ["Sign out", "Sign out"]]);
  screen.change(false);                                                 // wider: open, the words shown
  expect(tips().every(([, tip]) => tip === null)).toBe(true);
  screen.change(true);
  [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === "Policies").click();
  await wait(200);                                                      // the rail drawn again: still with tooltips
  expect(tips().every(([words, tip]) => tip === words)).toBe(true);
});

test("the phone's drawer shows the words: no tooltips there", async () => {
  await employee({ phone: true });
  expect(tips().every(([, tip]) => tip === null)).toBe(true);
  phone.change(false);                                                  // wider than 760 px, 1080 or less: folded
  expect(tips().every(([words, tip]) => tip === words)).toBe(true);
  phone.change(true);
  expect(tips().every(([, tip]) => tip === null)).toBe(true);
});

test("the style sheet: the folded rail's page buttons fill its width", () => {
  const block = CSS.match(/@media\(min-width:761px\)\{([\s\S]*?)\n\}/)[1];
  expect(block).toMatch(/\n {2}html\[data-fold="1"\] \.side-nav\{align-self:stretch\}/);
  expect(CSS).toMatch(/\n\.side-nav \.tab\{display:flex;[^}]*width:100%/);       // each button its nav's width
});
