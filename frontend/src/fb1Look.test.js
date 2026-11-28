// Phase 8, FB1: the first browser look's layout defects, pinned where jsdom has no layout - the rules are read, as
// reflow.test.js reads them (each defect's id from `browser_p8_after1.md`).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");
// the text of every `@media <query> { ... }` block, joined
function media(query) {
  const open = `@media ${query} {`;
  const parts = [];
  for (let at = css.indexOf(open); at !== -1; at = css.indexOf(open, at + 1)) {
    let depth = 0;
    let i = at + open.length - 1;
    for (; i < css.length; i += 1) {
      if (css[i] === "{") depth += 1;
      else if (css[i] === "}" && (depth -= 1) === 0) break;
    }
    parts.push(css.slice(at + open.length, i));
  }
  return parts.join("\n");
}
// the declarations of `selector` in `text` (a rule of several selectors counts for each)
const declsOf = (text, selector) => [...text.matchAll(/([^{}@]+)\{([^{}]*)\}/g)]
  .filter(([, s]) => s.split(",").map((x) => x.trim()).includes(selector)).map(([, , d]) => d).join("\n");
const PHONE = "(max-width: 760px)";

describe("B1-3: a super administrator's top bar fits 320 px", () => {
  test("on a phone the actions take their own row and may shrink - so may the organisation picker", () => {
    const phone = media(PHONE);
    expect(declsOf(phone, ".topbar .actions")).toMatch(/flex:\s*1 1 100%/);
    expect(declsOf(phone, ".topbar .actions")).toMatch(/min-width:\s*0/);
    expect(declsOf(phone, ".org-pick")).toMatch(/min-width:\s*0/);
    expect(declsOf(phone, ".org-pick .select")).toMatch(/min-width:\s*0/);
  });
});

describe("B1-4: a band chip keeps its dot, and the band distribution's chips fit their words", () => {
  test("the dot never shrinks and the words never wrap", () => {
    expect(declsOf(css, ".chip .dot")).toMatch(/flex:\s*none/);
    expect(declsOf(css, ".chip")).toMatch(/white-space:\s*nowrap/);
  });

  test("the distribution is one grid: its chip column is as wide as its widest chip, the same in every row", () => {
    expect(declsOf(css, ".dist")).toMatch(/display:\s*grid/);
    expect(declsOf(css, ".dist")).toMatch(/grid-template-columns:\s*max-content\b/);
    expect(declsOf(css, ".dist-row")).toMatch(/display:\s*contents/);
    const overview = readFileSync(join(process.cwd(), "src", "components", "Overview.jsx"), "utf-8");
    expect(overview).toMatch(/<div className="dist">\s*\{\["Low", "Moderate", "High", "Critical"\]/);
  });
});

describe("B1-6: a heading the console focuses keeps its ring - around its words", () => {
  test.each(["h1", "h2", "h3"])("a focusable %s is as wide as its words, never its card", (tag) => {
    expect(declsOf(css, `${tag}[tabindex="-1"]`)).toMatch(/width:\s*fit-content/);
    expect(declsOf(css, `${tag}[tabindex="-1"]`)).toMatch(/max-width:\s*100%/);
  });

  test("and the ring stays (N706): only what is not a heading loses it", () => {
    expect(css).toMatch(/\[tabindex="-1"\]:focus:not\(h1, h2, h3\)\s*\{\s*outline:\s*none;\s*\}/);
  });
});

describe("B1-8: on a phone a panel's title keeps its row - its filters go under it", () => {
  test("the panel's head wraps and the filters take a whole row", () => {
    const phone = media(PHONE);
    expect(declsOf(phone, ".panel-head")).toMatch(/flex-wrap:\s*wrap/);
    expect(declsOf(phone, ".panel-head .filters")).toMatch(/flex:\s*1 1 100%/);
  });
});
