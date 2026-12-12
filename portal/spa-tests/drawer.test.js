// Phase 8, item 8 (BW2): below 760 px the rail is a drawer behind the phone bar's menu button. Closed, the drawer
// is inert (and hidden by the style sheet): Tab and a screen reader never reach what is not on the screen. Open,
// the rest of the page is inert, the focus goes into the drawer - to the page shown - and Escape, the shade
// beside it, a page chosen in it, a sign-out and a wider screen close it. A page chosen there moves the focus to
// the new page's heading (the drawer is gone). On a wider screen nothing of this applies. jsdom has no layout: the
// browser check confirms what the style sheet draws.
import { CSS, employeePages, loadPortal, phone, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const open = () => document.querySelector(".shell").classList.contains("drawer-open");
// the page behind the open drawer: #view - not main, which holds the page's messages (B2-1 / RS2, drawer-open.test.js)
const state = () => [$("menuBtn").getAttribute("aria-expanded"), open(), $("rail").hasAttribute("inert"),
                     $("view").hasAttribute("inert"), $("scrim").hidden];
let server, page;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(options = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": { body: [] }, "POST /api/portal/auth/logout": { body: {} } });
  page = loadPortal(options);
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
function escape() {
  const key = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  (document.activeElement || document.body).dispatchEvent(key);
  return key;
}

describe("on a phone (760 px or narrower)", () => {
  test("the drawer starts closed - unreachable - and the menu button says so", async () => {
    await employee({ phone: true });
    expect(state()).toEqual(["false", false, true, false, true]);
    expect($("menuBtn").textContent.trim()).toBe("Menu");
    expect($("menuBtn").getAttribute("aria-controls")).toBe("rail");
  });

  test("open, the page behind is inert and the focus is on the page shown; Escape closes and gives the focus back", async () => {
    await employee({ phone: true });
    $("menuBtn").focus();
    $("menuBtn").click();
    expect(state()).toEqual(["true", true, false, true, false]);
    expect(document.activeElement).toBe($("sideNav").querySelector('[aria-current="page"]'));
    expect(escape().defaultPrevented).toBe(true);
    expect(state()).toEqual(["false", false, true, false, true]);
    expect(document.activeElement).toBe($("menuBtn"));
  });

  test("the shade beside it closes it, and the menu button closes it too", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    $("scrim").click();
    expect(open()).toBe(false);
    $("menuBtn").click();
    $("menuBtn").click();
    expect(state()).toEqual(["false", false, true, false, true]);
  });

  test("a page chosen in it: the drawer closes and the focus is on the new page's heading", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === "History").click();
    await wait(200);
    expect(state()).toEqual(["false", false, true, false, true]);
    expect($("empbody").textContent.trim()).toBe("No attempts yet.");
    expect(document.activeElement).toBe(document.querySelector("#view h1"));
  });

  test("signing out closes it", async () => {
    await employee({ phone: true });
    $("menuBtn").click();
    $("logoutBtn").click();
    await wait(200);
    expect(state()).toEqual(["false", false, true, false, true]);
  });
});

describe("on a wider screen", () => {
  test("nothing is inert, and a screen that grows past 760 px closes an open drawer", async () => {
    await employee({ phone: false });
    expect(state()).toEqual(["false", false, false, false, true]);
    $("menuBtn").click();                                  // hidden there - even pressed, no drawer opens
    expect(state()).toEqual(["false", false, false, false, true]);
    unloadPortal();
    await employee({ phone: true });
    $("menuBtn").click();
    phone.change(false);
    expect(state()).toEqual(["false", false, false, false, true]);
    phone.change(true);
    expect(state()).toEqual(["false", false, true, false, true]);
  });

  test("Escape on a wider screen is left to the page (no drawer to close)", async () => {
    await employee({ phone: false });
    expect(escape().defaultPrevented).toBe(false);
  });
});

test("the style sheet: below 760 px a fixed drawer, hidden while closed, shown open; the menu's 44 px", () => {
  const block = CSS.match(/@media\(max-width:760px\)\{([\s\S]*?)\n\}/)[1];
  expect(block).toMatch(/\n {2}\.rail\{[^}]*position:fixed[^}]*visibility:hidden/);
  expect(block).toMatch(/\.shell\.drawer-open \.rail\{[^}]*visibility:visible/);
  expect(block).toMatch(/\.menu-btn\{[^}]*min-height:44px/);
  expect(CSS).toMatch(/\n\.phone-bar\{display:none\}/);
});
