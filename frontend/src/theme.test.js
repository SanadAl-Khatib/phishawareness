// Phase 8, S5 (N707): the console's light / dark theme follows the system's setting until the person chooses -
// also when the system changes while the page is open - and dark where nothing is known. The choice is kept as
// `phish_console_theme` = "light" | "dark"; another stored value counts as none and is removed (E2b's rule).
// The same cases run against the page's boot script (public/theme-boot.js: before the first paint) and against
// src/theme.js (the running page).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { afterEach, describe, expect, test, vi } from "vitest";
import { THEME_EVENT, THEME_KEY, chooseTheme, chosenTheme, currentTheme, followTheme, showTheme } from "./theme.js";

// the system's setting: a fake matchMedia whose change the test can make
function system(light) {
  const state = { light };
  const heard = new Set();
  const query = {
    media: "(prefers-color-scheme: light)",
    get matches() { return state.light; },
    addEventListener: (type, f) => type === "change" && heard.add(f),
    removeEventListener: (type, f) => heard.delete(f),
  };
  vi.stubGlobal("matchMedia", vi.fn((q) => (q === query.media ? query : { matches: false, addEventListener() {},
    removeEventListener() {} })));
  return { change(next) { state.light = next; heard.forEach((f) => f({ matches: next, media: query.media })); }, heard };
}
const shown = () => document.documentElement.getAttribute("data-theme");
afterEach(() => {
  document.documentElement.removeAttribute("data-theme");
  document.documentElement.removeAttribute("data-theme-chosen");      // a choice storage could not keep (RR7)
});

// [what, set up, expected theme, expected stored value afterwards]
const CASES = [
  ["no choice, the system light", () => system(true), "light", null],
  ["no choice, the system dark", () => system(false), "dark", null],
  ["no choice, the system cannot be asked", () => {}, "dark", null],
  ["a stored choice wins over the system", () => { system(true); localStorage.setItem(THEME_KEY, "dark"); }, "dark", "dark"],
  ["a stored light", () => { system(false); localStorage.setItem(THEME_KEY, "light"); }, "light", "light"],
  ["a value of another shape counts as none and is removed", () => { system(true); localStorage.setItem(THEME_KEY, "blue"); },
    "light", null],
  ["an empty value too", () => { system(false); localStorage.setItem(THEME_KEY, ""); }, "dark", null],
  ["storage that throws: the system's", () => {
    system(true);
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("storage off"); });
  }, "light", undefined],
];

describe("the running page (src/theme.js)", () => {
  test.each(CASES)("%s", (_, setUp, theme, stored) => {
    setUp();
    expect(currentTheme()).toBe(theme);
    showTheme();
    expect(shown()).toBe(theme);
    if (stored !== undefined) {
      vi.restoreAllMocks();
      expect(localStorage.getItem(THEME_KEY)).toBe(stored);
    }
  });

  test("choosing keeps the choice and shows it, and says so to the page", () => {
    system(false);
    const told = vi.fn();
    window.addEventListener(THEME_EVENT, told);
    chooseTheme("light");
    window.removeEventListener(THEME_EVENT, told);
    expect(localStorage.getItem(THEME_KEY)).toBe("light");
    expect(chosenTheme()).toBe("light");
    expect(shown()).toBe("light");
    expect(told).toHaveBeenCalledTimes(1);
  });

  test("a choice that cannot be stored still shows, for this page", () => {
    system(false);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("storage off"); });
    chooseTheme("light");
    expect(shown()).toBe("light");
  });

  // FR1 (the React review's RR7): such a choice holds for the page - a change of the system's setting or a storage
  // event does not undo it
  test("a choice storage cannot keep holds for the page", () => {
    const os = system(false);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("storage off"); });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("storage off"); });
    const stop = followTheme();
    chooseTheme("light");
    os.change(false);
    expect(shown()).toBe("light");
    window.dispatchEvent(new StorageEvent("storage", { key: THEME_KEY }));
    expect(shown()).toBe("light");
    stop();
  });

  test("while nothing is chosen, a change of the system's setting is followed at once", () => {
    const os = system(false);
    const stop = followTheme();
    showTheme();
    expect(shown()).toBe("dark");
    os.change(true);
    expect(shown()).toBe("light");
    stop();
    expect(os.heard.size).toBe(0);
  });

  test("once chosen, a change of the system's setting is not followed", () => {
    const os = system(false);
    const stop = followTheme();
    chooseTheme("dark");
    os.change(true);
    expect(shown()).toBe("dark");
    stop();
  });

  test("a choice made in another tab is followed here", () => {
    system(false);
    const stop = followTheme();
    showTheme();
    localStorage.setItem(THEME_KEY, "light");
    window.dispatchEvent(new StorageEvent("storage", { key: THEME_KEY, newValue: "light" }));
    expect(shown()).toBe("light");
    stop();
  });
});

describe("before the first paint (public/theme-boot.js)", () => {
  const BOOT = join(process.cwd(), "public", "theme-boot.js");     // run from frontend/

  test.each(CASES)("%s", async (_, setUp, theme, stored) => {
    setUp();
    vi.resetModules();
    await import(/* @vite-ignore */ `${BOOT}?case=${Math.random()}`);
    expect(shown()).toBe(theme);
    if (stored !== undefined) {
      vi.restoreAllMocks();
      expect(localStorage.getItem(THEME_KEY)).toBe(stored);
    }
  });

  test("the page file runs it in its head, from this site, before anything else is loaded", () => {
    const html = readFileSync(join(process.cwd(), "index.html"), "utf-8");
    const head = html.slice(0, html.indexOf("</head>"));
    expect(head).toMatch(/<script src="\/theme-boot\.js"><\/script>/);
    expect(head.indexOf("theme-boot.js")).toBeLessThan(head.search(/<link rel="stylesheet"|type="module"/) === -1
      ? Infinity : head.search(/<link rel="stylesheet"|type="module"/));
    expect(html).not.toMatch(/data-theme=/);                       // nothing hard-coded: the script decides
    expect(readFileSync(BOOT, "utf-8")).toMatch(new RegExp(THEME_KEY));
  });
});
