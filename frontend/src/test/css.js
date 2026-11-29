// Reading the console's stylesheet in tests (jsdom has no layout - the rules are read, as reflow.test.js reads them):
// the text without comments, the blocks of an @media query, the text outside every @media block, and the
// declarations of a selector in a text (a rule of several selectors counts for each).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

export const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");

function blocks(query) {
  const open = query === null ? "@media" : `@media ${query} {`;
  const found = [];
  for (let at = css.indexOf(open); at !== -1; at = css.indexOf(open, at + 1)) {
    let depth = 0;
    let i = css.indexOf("{", at);
    const body = i + 1;
    for (; i < css.length; i += 1) {
      if (css[i] === "{") depth += 1;
      else if (css[i] === "}" && (depth -= 1) === 0) break;
    }
    found.push({ at, body, end: i });
  }
  return found;
}
export const media = (query) => blocks(query).map((b) => css.slice(b.body, b.end)).join("\n");
// where in the stylesheet a query's blocks begin - for an order that must hold (a later rule wins)
export const mediaAt = (query) => blocks(query).map((b) => b.at);
export function outside() {
  let text = css;
  for (const b of blocks(null).reverse()) text = text.slice(0, b.at) + text.slice(b.end + 1);
  return text;
}
export const declsOf = (text, selector) => [...text.matchAll(/([^{}@]+)\{([^{}]*)\}/g)]
  .filter(([, s]) => s.split(",").map((x) => x.trim()).includes(selector)).map(([, , d]) => d).join("\n");
// ... in the whole sheet, every width's rules joined (the code review's RC3: three test files had a copy of their own)
export const rulesFor = (selector) => declsOf(css, selector);
