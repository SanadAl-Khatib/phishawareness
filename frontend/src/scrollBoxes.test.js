// Phase 8, FB1 (the browser look's B1-2): what is placed absolutely - a screen reader's `.sr-only` text - stays
// inside a box that scrolls or clips it only when that box is its containing block. "No earlier period" in the
// Trends table was not: it escaped the table's scroll box and the page scrolled 193 px sideways at 320 px. So every
// box of the console that scrolls or clips is positioned, and no component makes one with an inline style - they
// take .scroll-x, which is positioned. (jsdom has no layout: the rules are read, as reflow.test.js reads them.)
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const src = join(process.cwd(), "src");                                    // run from frontend/
const css = readFileSync(join(src, "styles.css"), "utf-8");
const rules = [...css.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(([, selector, decls]) => ({ selector: selector.trim(), decls }));
const SCROLLS_OR_CLIPS = /(^|[;\s])overflow(-x|-y)?:\s*(auto|scroll|hidden|clip)\b/;
const POSITIONED = /(^|[;\s])position:\s*(relative|absolute|fixed|sticky)\b/;
function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.jsx$/.test(name) && !/\.test\.jsx$/.test(name) ? [path] : [];
  });
}

test("every rule that makes a box scroll or clip also positions it - absolutely placed text stays inside", () => {
  const loose = rules.filter((r) => SCROLLS_OR_CLIPS.test(r.decls) && !POSITIONED.test(r.decls)).map((r) => r.selector);
  expect(loose).toEqual([]);
});

test("the Trends table's scroll box is one of them (B1-2)", () => {
  const wrap = rules.find((r) => r.selector === ".trend-table-wrap");
  expect(wrap.decls).toMatch(SCROLLS_OR_CLIPS);
  expect(wrap.decls).toMatch(POSITIONED);
});

test("no component scrolls a box with an inline style: .scroll-x does it, positioned", () => {
  const inline = sources(src).filter((file) => /\boverflow[XY]?\s*:/.test(readFileSync(file, "utf-8")))
    .map((file) => file.slice(src.length + 1));
  expect(inline).toEqual([]);
  const scrollX = rules.find((r) => r.selector === ".scroll-x");
  expect(scrollX.decls).toMatch(/overflow-x:\s*auto/);
  expect(scrollX.decls).toMatch(POSITIONED);
});
