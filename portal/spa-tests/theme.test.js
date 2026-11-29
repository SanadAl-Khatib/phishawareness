// Phase 8, item 4 (decision 5, N707): the page's theme follows the system's light / dark setting - also while the
// page is open - until the person chooses; then their choice, kept in this browser. A small script of the page's
// own (js/theme.js, in <head>) sets it before the first paint, so the page never flashes the other palette. Only
// that script touches localStorage, one key with one of two values; anything else kept there counts as none and
// is removed. Here the browser's setting is a stub (jsdom has none) and the page is loaded as the browser loads it.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { HEAD_SCRIPTS, SOURCE, loadPortal, portalServer, system, unloadPortal, wait } from "./harness.js";
import { PALETTES } from "./cascade.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const THEME_JS = readFileSync(join(STATIC, "js", "theme.js"), "utf-8");
const html = () => document.documentElement;
const bar = () => document.querySelector('meta[name="theme-color"]').getAttribute("content");
let server;

beforeEach(() => {
  vi.useFakeTimers();
  server = portalServer();
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const open = async (options = {}) => {
  const page = loadPortal(options);
  page.App.boot();
  await wait(200);
  return page;
};

describe("before the person chooses, the page follows the system (decision 5)", () => {
  test("a dark system: dark - before the page's own code runs", async () => {
    loadPortal({ prefersLight: false });
    expect(html().getAttribute("data-theme")).toBe("dark");          // set by <head>, before the body's scripts
    expect(bar()).toBe(PALETTES.dark["--bg"]);
  });

  test("a light system: light, and the browser's bar in the light page colour", async () => {
    await open({ prefersLight: true });
    expect(html().getAttribute("data-theme")).toBe("light");
    expect(bar()).toBe(PALETTES.light["--bg"]);
  });

  test("the system changes while the page is open: the page follows at once, both ways", async () => {
    await open({ prefersLight: false });
    system.change(true);
    expect(html().getAttribute("data-theme")).toBe("light");
    expect(bar()).toBe(PALETTES.light["--bg"]);
    system.change(false);
    expect(html().getAttribute("data-theme")).toBe("dark");
  });
});

describe("the person's choice", () => {
  test("is shown at once, kept for the next visit, and wins over the system - also when it changes", async () => {
    await open({ prefersLight: false });
    window.PortalPrefs.choose("light");
    expect(html().getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem("portal_theme")).toBe("light");
    system.change(false);
    expect(html().getAttribute("data-theme")).toBe("light");
    await open({ prefersLight: false, sameTab: true });               // the next visit, the same browser
    expect(html().getAttribute("data-theme")).toBe("light");
    window.PortalPrefs.choose("dark");
    system.change(true);
    expect(html().getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("portal_theme")).toBe("dark");
  });

  test("a value of another shape counts as none: the system's theme, and the value is removed", async () => {
    localStorage.setItem("portal_theme", "blue");
    await open({ prefersLight: true, sameTab: true });
    expect(html().getAttribute("data-theme")).toBe("light");
    expect(localStorage.getItem("portal_theme")).toBeNull();
  });

  test("nothing but dark or light can be chosen", async () => {
    await open({ prefersLight: false });
    window.PortalPrefs.choose("blue");
    expect([html().getAttribute("data-theme"), localStorage.getItem("portal_theme")]).toEqual(["dark", null]);
  });

  test("a browser that keeps nothing: the system's theme at load, and a choice still shown in this page", async () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    const setItem = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    await open({ prefersLight: true });
    expect(html().getAttribute("data-theme")).toBe("light");
    window.PortalPrefs.choose("dark");
    expect(html().getAttribute("data-theme")).toBe("dark");
    system.change(true);
    expect(html().getAttribute("data-theme")).toBe("dark");          // chosen here: kept for this page
    getItem.mockRestore();
    setItem.mockRestore();
  });
});

describe("where it runs, and what it keeps", () => {
  test("<head> runs js/theme.js before the style sheet - the first paint is already the right palette", () => {
    expect(HEAD_SCRIPTS).toEqual(["js/theme.js"]);
    const head = INDEX.match(/<head>([\s\S]*)<\/head>/)[1];
    expect(head.indexOf('<script src="/js/theme.js"></script>')).toBeLessThan(head.indexOf('rel="stylesheet"'));
    expect(head).toContain('<meta name="color-scheme" content="dark light">');
    expect(head).toContain(`<meta name="theme-color" content="${PALETTES.dark["--bg"]}">`);
  });

  test("only js/theme.js touches localStorage, and only its own key - nothing of an account", () => {
    expect(SOURCE).not.toMatch(/localStorage\.(setItem|getItem)/);       // the page's other code: nothing
    // the theme's key, and since item 7 the rail's fold (portal_nav_collapsed) - never anything of an account
    expect([...THEME_JS.matchAll(/'(portal_[a-z_]+)'/g)].map((m) => m[1])).toEqual(["portal_theme", "portal_nav_collapsed"]);
    // (the bar's colour per palette is what the page does - the tests above; RC12 dropped a pin of theme.js's text)
    expect(PALETTES.dark["--bg"]).toBe("#080d12");
    expect(PALETTES.light["--bg"]).toBe("#f1f3f4");
  });
});
