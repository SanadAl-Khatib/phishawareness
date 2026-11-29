// Phase 8, B2-1 (the second browser look) and the portal's half of RS2 (the security review): the phone's open
// drawer. While it is open everything outside it is out of reach - the menu button under it too (it was a Tab stop
// the drawer covered: the focus vanished for one stop, WCAG 2.4.11); Tab and Shift+Tab go round inside it; its first
// stop is a named "Close menu" button (a touch screen reader has no Escape key), drawn only while the rail is the
// drawer. The page's messages - the shell's live regions - never go inert with the page: an alert that comes while
// the drawer is open is heard (an inert region is out of the accessibility tree, and its change is never said). They
// stay in the main landmark; what goes inert is the page itself. jsdom has no inert behaviour and no layout: these
// tests read the attributes the browser acts on; the browser look confirms the stacking.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const open = () => document.querySelector(".shell").classList.contains("drawer-open");
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve "
  + "it. Your administrators have been told.";
// what Tab can stop at: a control, a link, or an element a page put in the tab order (a closed dialog is not drawn)
const stops = () => [...document.querySelectorAll('a[href], button, input, select, textarea, [tabindex]')]
  .filter((el) => el.getAttribute("tabindex") !== "-1" && !el.closest("dialog:not([open])"));
// the shell's live regions: those of no page and no dialog
const shellRegions = () => [...document.querySelectorAll('[role="alert"], [role="status"], [aria-live]')]
  .filter((el) => !$("view").contains(el) && !el.closest("dialog"));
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
  return page;
}
async function startPage(options = {}) {
  server = portalServer({});
  const page = loadPortal(options);
  page.App.boot();
  await wait(200);
  return page;
}
// a key pressed on `from`: true when the page took it (the browser does nothing more with it)
function press(from, name, { shift = false } = {}) {
  from.focus();
  const key = new KeyboardEvent("keydown", { key: name, shiftKey: shift, bubbles: true, cancelable: true });
  from.dispatchEvent(key);
  return key.defaultPrevented;
}
const tab = (from, options) => press(from, "Tab", options);

describe("on a phone, the open drawer", () => {
  test("leaves nothing outside it in reach - the menu button under it neither; closed, Menu is reachable again", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    expect(open()).toBe(true);
    const outside = stops().filter((el) => !$("rail").contains(el) && !el.closest("[inert]"));
    expect(outside.map((el) => el.id || el.outerHTML.slice(0, 50))).toEqual([]);
    expect($("menuBtn").closest("[inert]")).not.toBeNull();
    $("scrim").click();
    expect(open()).toBe(false);
    expect($("menuBtn").closest("[inert]")).toBeNull();
    expect(stops().filter((el) => el.closest("[inert]") && !$("rail").contains(el))).toEqual([]);
  });

  test("starts with a named \"Close menu\" button: it closes the drawer and gives the focus back to Menu", async () => {
    await employee({ phone: true });
    $("menuBtn").focus();
    $("menuBtn").click();
    const close = $("rail").querySelector("button");
    expect(close).toBe($("drawerClose"));
    expect([close.type, close.textContent.trim()]).toEqual(["button", "Close menu"]);
    const svg = close.querySelector("svg");
    expect([svg.getAttribute("aria-hidden"), svg.getAttribute("focusable")]).toEqual(["true", "false"]);
    close.click();
    expect([open(), $("menuBtn").getAttribute("aria-expanded")]).toEqual([false, "false"]);
    expect(document.activeElement).toBe($("menuBtn"));
  });

  test("Tab past its last stop comes back to its first, Shift+Tab before its first goes to its last", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    expect(tab($("logoutBtn"))).toBe(true);
    expect(document.activeElement).toBe($("drawerClose"));
    expect(tab($("drawerClose"), { shift: true })).toBe(true);
    expect(document.activeElement).toBe($("logoutBtn"));
    // in between, the browser moves the focus itself; any other key is the button's own
    expect(tab($("themeBtn"))).toBe(false);
    expect(tab($("themeBtn"), { shift: true })).toBe(false);
    expect(tab($("drawerClose"))).toBe(false);
    expect(press($("logoutBtn"), "Enter")).toBe(false);
    expect(document.activeElement).toBe($("logoutBtn"));
  });

  test("the round goes over the stops really drawn - at the start page Sign out is not one", async () => {
    await startPage({ phone: true });
    // jsdom reads no linked style sheet: the page's own rule that takes Sign out away there, as a browser has it
    const sheet = document.createElement("style");
    sheet.textContent = CSS.match(/\n(\.hidden\{[^}]*\})/)[1];
    document.head.appendChild(sheet);
    expect(window.getComputedStyle($("logoutBtn")).display).toBe("none");
    $("menuBtn").click();
    expect(open()).toBe(true);
    expect(tab($("themeBtn"))).toBe(true);
    expect(document.activeElement).toBe($("drawerClose"));
    expect(tab($("drawerClose"), { shift: true })).toBe(true);
    expect(document.activeElement).toBe($("themeBtn"));
  });

  test("keeps the page's messages heard: none of them goes inert, and an alert said meanwhile is heard", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    expect(shellRegions().map((el) => el.id)).toEqual(["say", "oops", "outside", "left-in", "toast"]);
    for (const el of shellRegions()) {
      expect(el.closest("[inert]"), el.id).toBeNull();
      expect(el.closest("main"), el.id).not.toBeNull();             // in a landmark: the main part
    }
    expect($("view").closest("[inert]")).not.toBeNull();            // the page itself is out of reach
    server.on("GET /api/portal/auth/session", { status: 401, body: { detail: OUTSIDE, code: "outside_country" } });
    await wait(60_000);                                              // the session's next check
    expect(open()).toBe(true);
    expect($("outside").textContent).toBe(OUTSIDE);
    expect($("outside").closest("[inert]")).toBeNull();
  });
});

describe("on a wider screen", () => {
  test("there is no drawer and no round: Tab is the browser's", async () => {
    await employee({ phone: false });
    $("menuBtn").click();
    expect(open()).toBe(false);
    expect(tab($("logoutBtn"))).toBe(false);
    expect(tab($("themeBtn"), { shift: true })).toBe(false);
    expect(stops().filter((el) => el.closest("[inert]"))).toEqual([]);
  });
});

test("the style sheet: the close button is drawn only below 760 px, a 44 px target there", () => {
  expect(CSS).toMatch(/\n\.drawer-close\{display:none\}/);
  const block = CSS.match(/@media\(max-width:760px\)\{([\s\S]*?)\n\}/)[1];
  const rule = block.match(/\n {2}\.drawer-close\{([^}]*)\}/);
  expect(rule).not.toBeNull();
  expect(rule[1]).toMatch(/display:inline-flex/);
  expect(rule[1]).toMatch(/min-height:44px/);
  expect(rule[1]).toMatch(/min-width:44px/);
});
