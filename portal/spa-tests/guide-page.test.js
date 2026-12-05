// Phase 8, the portal plan's item 19 (N1802) - the portal's twin of the console's GuideLayout.test.js: the portal's
// guide (docs/PORTAL_GUIDE.md, section 2a "The page in a browser") says how the page is laid out and used since
// Phase 8. Each width, height, count and stored key it gives is held here to the file that sets it, so a change there
// fails here until the guide follows. The guide is read as a file, its lines joined. (Written in the brief's item 5,
// after the section of item 1: its red is shown by its mutations, muts_p8_c56doc_5.py.)
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");     // run from frontend/
const read = (...path) => readFileSync(join(STATIC, ...path), "utf-8");
const guide = readFileSync(join(process.cwd(), "..", "docs", "PORTAL_GUIDE.md"), "utf-8").replace(/\s+/g, " ");
const START = "## 2a. The page in a browser (Phase 8)";
const page = guide.slice(guide.indexOf(START), guide.indexOf(" ## 3. "));
// the one value a pattern finds in a file - none is a failure, named by the pattern
const one = (text, pattern) => {
  const found = text.match(pattern);
  expect(found, String(pattern)).not.toBeNull();
  return found[1];
};

test("the guide has its section on the page, between the architecture and the employee's lifecycle", () => {
  expect(guide.indexOf(START)).toBeGreaterThan(guide.indexOf("## 2. Architecture"));
  expect(guide.indexOf(START)).toBeLessThan(guide.indexOf(" ## 3. "));
  expect(page.length).toBeGreaterThan(2000);
});

test("its widths, heights and stored keys are the page's", () => {
  const theme = read("js", "theme.js");
  const core = read("js", "core.js");
  const css = read("css", "portal.css");
  expect(page).toContain(`column at most ${one(css, /\.wrap\{max-width:(\d+)px/)} px wide`);
  expect(page).toContain(`icons ${one(css, /html\[data-fold="1"\] \.shell\{grid-template-columns:(\d+)px/)} px wide`);
  expect(page).toContain(`a window ${one(theme, /matchMedia\('\(max-width: (\d+)px\)'\)/)} px wide or narrower starts `
    + "folded");
  expect(page).toContain(`kept in that browser (\`${one(theme, /const NAV = '([^']+)'/)}\`)`);
  expect(page).toContain(`a window ${one(core, /matchMedia\('\(max-width: (\d+)px\)'\)/)} px wide or narrower - the `
    + "rail is a drawer");
  expect(page).toContain(`In a window at least ${one(css, /@media\(max-width:760px\) and \(min-height:(\d+)px\)/)} px `
    + "tall the bar stays at the top");
  expect(page).toContain(`kept in that browser (\`${one(theme, /const THEME = '([^']+)'/)}\`;`);
});

test("its notes are the page's toasts: three at most, each with its Dismiss; the sync's goes when it answers", () => {
  const core = read("js", "core.js");
  expect(page).toContain(`the newest on top, ${{ 3: "three" }[one(core, /const TOASTS_MOST=(\d+);/)]} at most`);
  expect(core).toContain("x.setAttribute('aria-label','Dismiss: '+msg)");
  expect(page).toContain("(\"Dismiss:\" and the note's words, to a screen reader)");
  const admin = read("js", "admin.js");
  expect(admin).toContain("const syncing=App.toast('Syncing with PhishAwareness...');");
  expect(admin).toContain("finally{ App.untoast(syncing); }");
  expect(page).toContain("\"Syncing with PhishAwareness...\" goes when the sync answers");
});
