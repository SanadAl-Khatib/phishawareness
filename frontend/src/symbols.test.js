// Phase 8, FR1 (the accessibility review's RA8, wider than S6's / N732's three glyphs): no symbol a screen reader
// would read aloud - "black circle", "check mark", "upwards arrow" - is in what it reads. Every such character in a
// component is inside an `aria-hidden` span (or gone): the words beside it already say the state.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const src = join(process.cwd(), "src");                                    // run from frontend/
const SYMBOLS = /[\u25cf\u25cb\u2713\u2b06\u2193\u25b2\u25bc\u25c7\u2b07\u21bb\u2715\u203a\u2197\u2191\u2190\u2192]/g;
function components(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return components(path);
    return /\.jsx$/.test(name) && !/\.test\.jsx$/.test(name) ? [path] : [];
  });
}

test("every symbol in a component sits inside an aria-hidden span", () => {
  const read = [];
  for (const file of components(src)) {
    const text = readFileSync(file, "utf-8").replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, (c) => " ".repeat(c.length));
    for (const m of text.matchAll(SYMBOLS)) {
      const opened = text.lastIndexOf('aria-hidden="true"', m.index);
      const closed = text.lastIndexOf("</span>", m.index);
      if (opened === -1 || closed > opened) {
        read.push(`${file.slice(src.length + 1)}: ${text.slice(Math.max(0, m.index - 30), m.index + 10).trim()}`);
      }
    }
  }
  expect(read).toEqual([]);
});
