// Phase 8, the portal plan's item 19 (N1802) - the portal's twin of the console's GuideLayout.test.js: the portal's
// guide (docs/PORTAL_GUIDE.md, section 2a "The page in a browser") says how the page is laid out and used since
// Phase 8. Each width, height, count and stored key it gives is held here to the file that sets it, so a change there
// fails here until the guide follows. The guide is read as a file, its lines joined. (Written in the brief's item 5,
// after the section of item 1: its red is shown by its mutations, muts_p8_c56doc_5.py.) The documents' follow-up
// (DOC2, item c) adds what its "Messages" and "Installing" now say: the short window, the notes of a change, the end
// screen's note (N1805 with N1817), a Dismiss by pointer, and what the server's caching does (S56b-4).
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

// DOC2, item c - each held to the file that sets it
test("its notes: a change's words, the end screen's note, a Dismiss by pointer, the short window", () => {
  const core = read("js", "core.js");
  const admin = read("js", "admin.js");
  const employee = read("js", "employee.js");
  // the words of a change, a note on its own page too (the code review's C56b-6)
  expect(admin).toContain("if(drawn!==false || !here()) App.toast(words);");
  expect(admin).toContain("await done(here, 'Settings saved.', settings);");
  expect(employee).toContain("ACKNOWLEDGED='Policy acknowledged.'");
  expect(employee).toContain("if(drawn || !here()) App.toast(ACKNOWLEDGED);");
  expect(page).toContain("on their page (\"Settings saved.\", \"Policy acknowledged.\";");
  // said once its account left: only on the end screen, gone when a sign-in begins there (N1805 with N1817)
  expect(core).toContain("state.admin || state.empUser || !view().querySelector('#'+END_SCREEN) ? 0 : toast(msg);");
  expect(core).toContain("<h1>You are signed out</h1>");
  expect(core).toContain("function signInAgain(kind, tab='login'){\n    entered+=1; toastsGo();");
  expect(page).toContain("comes as a note on the \"You are signed out\" screen and goes when **Sign in again** or "
    + "**Forgot password?** is pressed; it is shown nowhere else");
  // a Dismiss by a pointer moves no page (N1750)
  expect(core).toContain("if(x) toastOut(x.closest('.toast'), ev.detail>0);");
  expect(core).toContain("back.focus({preventScroll:byPointer})");
  expect(page).toContain("pressed with the mouse or a finger, it leaves the page where it is");
  // the short window: the stack in the page's flow, no room kept (A56-1) - the sheet's height, the script's own
  const short = one(read("css", "portal.css"), /@media\(max-height:(\d+)px\)\{\s*\.toasts\{position:static/);
  expect(core).toContain(`inFlow=window.matchMedia('(max-height: ${short}px)').matches;`);
  expect(page).toContain(`In a window ${short} px tall or less`);
});

test("its caching is the server's: the page's own text files checked at every use, the answers never kept", () => {
  const server = readFileSync(join(process.cwd(), "..", "portal", "app", "middleware.py"), "utf-8");
  expect(server).toContain('_REVALIDATE = (".html", ".js", ".css", ".webmanifest")');
  expect(server).toContain('return path == "/" or path.endswith(_REVALIDATE)');
  expect(server).toContain('headers.setdefault("Cache-Control", "no-store")');
  expect(page).toContain("to check the page, its scripts, its style sheet and its manifest with it before each use "
    + "(`Cache-Control: no-cache`) - its fonts and icons carry no such header and are kept as the browser chooses - "
    + "and never to keep its answers (`no-store`)");
});
