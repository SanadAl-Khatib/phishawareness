// Phase 8, the small re-review's A-1 (the accessibility review of chat 56, MEDIUM - the portal's part): since N1512 a
// toast stays until it is dismissed, up to three of them, kept across pages (N1750) - fixed at the window's foot. In a
// window too short to show the page and the stack - a phone on its side (740 x 360), a window zoomed to 400 % (about
// 320 x 228 CSS px) - three ordinary toasts left about 0-20 px of the page in sight, and one long toast covered three
// quarters of it; the phone bar already scrolls away below A-9's line (480 px, N1132), the stack did not. The user's
// rule stays - no toast goes by itself: at such a window the stack is in the page's flow, at the main part's end (after
// the page, where it is read and tabbed), never fixed over it - and the page then keeps no room for it at its foot
// (N1752's room is for a stack that covers). The line is A-9's own: 480 px. jsdom has no layout and no media queries:
// the sheet's rules are read as text, matchMedia's answer for the short window is given by the test.
import { CSS, MIN, SOURCE, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] }, "GET /api/portal/admin/policies": { body: [] },
  "GET /api/portal/admin/modules": { body: [] },
};
// the short window's query, as the page asks it (the sheet's line - pinned below to be the same number)
const SHORT = "(max-height: 480px)";
let server, page, short;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const words = () => [...$("toasts").querySelectorAll(".toast")].map((t) => t.querySelector("span").textContent);
const room = () => document.documentElement.style.getPropertyValue("--toast-room");
// where the stack is drawn (jsdom draws nothing): its top and height in the window
const placed = (top, height) => { $("toasts").getBoundingClientRect = () => ({ top, height, bottom: top + height,
                                                                               left: 0, right: 0, width: 0 }); };
async function admin({ phone = true } = {}) {
  server = portalServer(READS);
  page = loadPortal({ phone });
  // the window's height (jsdom has none): the short window's query answers `short`; every other query as before
  short = false;
  const before = window.matchMedia;
  window.matchMedia = (query) => (query === SHORT
    ? { matches: short, media: query, addEventListener() {}, removeEventListener() {} } : before(query));
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  expect($("view").querySelector("h1").textContent).toBe("Overview");
}
function resized(isShort, top, height) {
  short = isShort;
  placed(top, height);
  window.dispatchEvent(new Event("resize"));
}

// the sheet: its rules, comments dropped; a media block's text by its head
const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
function block(head) {
  const at = plain.indexOf(head);
  expect(at, head).toBeGreaterThan(-1);
  let depth = 0, i = at + head.length - 1;
  for (; i < plain.length; i += 1) {
    depth += plain[i] === "{" ? 1 : plain[i] === "}" ? -1 : 0;
    if (depth === 0) break;
  }
  return { text: plain.slice(at + head.length, i), at };
}
const rulesOf = (text) => [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map((m) => ({ selectors: m[1].split(",").map((s) => s.trim().replace(/^.*\{/, "").trim()), decls: m[2],
                 end: m.index + m[0].length }));
const SHORT_BLOCK = "@media(max-height:480px){";

describe("a window too short for the page and the stack: the stack is in the page's flow (A56-1)", () => {
  test("the sheet: there the stack is not fixed - it is in the flow, and no rule after it sets its place again", () => {
    server = portalServer({});
    const { text, at } = block(SHORT_BLOCK);
    const own = rulesOf(text).filter((r) => r.selectors.includes(".toasts"));
    expect(own).toHaveLength(1);
    const decls = own[0].decls.replace(/\s/g, "");
    expect(decls).toContain("position:static");
    expect(decls).not.toMatch(/position:(fixed|sticky|absolute)/);
    // it comes after every other rule that names the stack - the phone's (a phone on its side is both) included - so
    // the place it gives is the one drawn
    const others = rulesOf(plain).filter((r) => r.selectors.includes(".toasts") && r.end <= at);
    expect(others.length).toBeGreaterThanOrEqual(2);          // the stack's own rule and the phone's
    const after = rulesOf(plain.slice(at + SHORT_BLOCK.length + text.length)).filter((r) => r.selectors
      .includes(".toasts"));
    expect(after).toEqual([]);
  });

  test("the line is A-9's own - the phone bar's (480 px) - and the script asks the same query as the sheet", () => {
    server = portalServer({});
    expect(plain).toContain("@media(max-width:760px) and (min-height:480px){");     // the bar sticks from there
    const sheet = Number(SHORT_BLOCK.match(/max-height:(\d+)px/)[1]);
    expect(sheet).toBe(480);
    const asked = [...SOURCE.matchAll(/matchMedia\('\(max-height: (\d+)px\)'\)/g)].map((m) => Number(m[1]));
    expect(asked).toEqual([sheet]);
    expect(SHORT).toBe(`(max-height: ${sheet}px)`);
  });

  test("in the flow it lies after the page, at the main part's end - where it is read and where Tab reaches it", () => {
    server = portalServer({});
    loadPortal();
    expect($("toasts").parentElement).toBe($("main"));
    expect($("view").nextElementSibling).toBe($("toasts"));
  });

  test("a toast in a short window: no room is kept at the page's foot - the stack covers nothing", async () => {
    await admin();
    short = true;
    placed(300, 70);                         // drawn in the flow, inside the window
    page.App.toast("Module created.");
    expect(words()).toEqual(["Module created."]);
    expect(room()).toBe("0px");
  });

  test("the window grows past the line - the stack fixed at its foot, its room kept; short again - none", async () => {
    await admin();
    short = true;
    placed(300, 70);
    page.App.toast("Module created.");
    expect(room()).toBe("0px");
    resized(false, 600, 146);                // the phone held upright again (jsdom's window: 768 px)
    expect(room()).toBe(`${768 - 600 + 10}px`);
    resized(true, 300, 146);                 // on its side again
    expect(room()).toBe("0px");
  });

  test("a wide window too short (a laptop's browser at 300 %) - the same rule, at any width", async () => {
    await admin({ phone: false });
    short = true;
    placed(250, 70);
    page.App.toast("Policy published.");
    expect(room()).toBe("0px");
  });

  test("a browser whose matchMedia refuses the question: the sheet's own rule - fixed at the foot, its room kept",
    async () => {
      await admin();
      const before = window.matchMedia;
      window.matchMedia = (query) => { if (query === SHORT) throw new Error("not supported"); return before(query); };
      placed(600, 146);
      page.App.toast("Module created.");
      expect(room()).toBe(`${768 - 600 + 10}px`);
    });

  test("the user's rule stays: no toast goes by itself in a short window - at most three, the newest first", async () => {
    await admin();
    short = true;
    placed(300, 70);
    for (const w of ["Module created.", "Policy published.", "Policy retired.", "Settings saved."]) page.App.toast(w);
    expect(words()).toEqual(["Settings saved.", "Policy retired.", "Policy published."]);
    await wait(10 * MIN);
    expect(words()).toEqual(["Settings saved.", "Policy retired.", "Policy published."]);
    expect(room()).toBe("0px");
  });
});
