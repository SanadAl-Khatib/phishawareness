// Phase 8's fix round, R-12: route.js keeps its own copies of what the address may name - the views (App.jsx's PAGES),
// People's sort columns (People.jsx's COLS) and bands (shared.jsx's BANDS), the Trends ranges (Trends.jsx's RANGES)
// and Manage's tabs (Manage.jsx) - and nothing tied the copies together: a view added to PAGES opened as the Overview
// from its own link; one in route.js that PAGES lacked threw at the first render (`allowed()`); a column or a tab added
// was dropped from the address and the saved view without a word. Each list is read where it lives (the components'
// source, as other tests read source files) and held equal to route.js's - both ways.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";
import { SETTINGS, VIEWS } from "./route.js";
import { BANDS } from "./components/shared.jsx";

const source = (file) => readFileSync(join(process.cwd(), "src", file), "utf-8");
const sorted = (list) => [...list].map(String).sort();
// the text of `const NAME = <open> ... <close>` in a file - one list, read where it is written
function block(text, start, close) {
  const at = text.indexOf(start);
  expect(at, start).toBeGreaterThan(-1);
  return text.slice(at, text.indexOf(close, at));
}

describe("route.js's copies are the lists they copy (R-12)", () => {
  test("the views: App.jsx's PAGES", () => {
    const pages = [...block(source("App.jsx"), "const PAGES = {", "\n};").matchAll(/^ {2}(\w+): \{/gm)].map((m) => m[1]);
    expect(pages.length).toBeGreaterThan(0);
    expect(sorted(VIEWS)).toEqual(sorted(pages));
  });

  test("People's sorts: its columns - and its bands: the console's", () => {
    const cols = [...block(source("components/People.jsx"), "const COLS = [", "\n];").matchAll(/\{ key: "(\w+)",/g)]
      .map((m) => m[1]);
    expect(cols.length).toBeGreaterThan(0);
    expect(sorted(SETTINGS.people.sort)).toEqual(sorted(cols));
    expect(sorted(SETTINGS.people.band)).toEqual(sorted(BANDS));
  });

  test("the Trends ranges", () => {
    const ranges = block(source("components/Trends.jsx"), "const RANGES = [", "]").slice("const RANGES = [".length)
      .split(",").map((w) => w.trim());
    expect(ranges.length).toBeGreaterThan(0);
    expect(sorted(SETTINGS.trends.weeks)).toEqual(sorted(ranges));
  });

  test("Manage's tabs", () => {
    const tabs = [...source("components/Manage.jsx").matchAll(/\btab\("(\w+)", "/g)].map((m) => m[1]);
    expect(tabs.length).toBeGreaterThan(0);
    expect(sorted(SETTINGS.manage.tab)).toEqual(sorted(tabs));
  });
});
