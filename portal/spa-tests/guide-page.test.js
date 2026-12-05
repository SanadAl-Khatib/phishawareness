// Phase 8, the portal plan's item 19 (N1802) - the portal's twin of the console's GuideLayout.test.js: the portal's
// guide (docs/PORTAL_GUIDE.md, section 2a "The page in a browser") says how the page is laid out and used since
// Phase 8. Each width, height, count and stored key it gives is held here to the file that sets it, so a change there
// fails here until the guide follows. The guide is read as a file, its lines joined. (Written in the brief's item 5,
// after the section of item 1: its red is shown by its mutations, muts_p8_c56doc_5.py.) The documents' follow-up
// (DOC2, item c) adds what its "Messages" and "Installing" now say: the short window, the notes of a change, the end
// screen's note (N1805 with N1817), a Dismiss by pointer, and what the server's caching does (S56b-4). DOC2's part A:
// each fact of the code is held by a PATTERN that a harmless rewrite of its line does not break (two pins broke on
// 5 Dec when a line gained a second declaration and another a stricter test - the facts stayed), with F8 (A56-2,
// N1959) and the text fields' focus look (N1804).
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
// a fact of the code, as a pattern: spaces around its parts may change, a line may gain or lose a neighbour
const holds = (text, pattern) => expect(text, String(pattern)).toMatch(pattern);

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
  // changed on purpose (DOC2's part A): it read `/const TOASTS_MOST=(\d+);/` - the line now declares F8_SAID too
  expect(page).toContain(`the newest on top, ${{ 3: "three" }[one(core, /\bTOASTS_MOST\s*=\s*(\d+)\b/)]} at most`);
  holds(core, /\.setAttribute\(\s*'aria-label'\s*,\s*'Dismiss: '\s*\+\s*msg\s*\)/);
  expect(page).toContain("(\"Dismiss:\" and the note's words, to a screen reader)");
  const admin = read("js", "admin.js");
  holds(admin, /\bsyncing\s*=\s*App\.toast\(\s*'Syncing with PhishAwareness\.\.\.'\s*\)/);
  holds(admin, /finally\s*\{\s*App\.untoast\(\s*syncing\s*\);?\s*\}/);
  expect(page).toContain("\"Syncing with PhishAwareness...\" goes when the sync answers");
});

// DOC2, item c - each held to the file that sets it
test("its notes: a change's words, the end screen's note, a Dismiss by pointer, the short window", () => {
  const core = read("js", "core.js");
  const admin = read("js", "admin.js");
  const employee = read("js", "employee.js");
  // the words of a change, a note on its own page too (the code review's C56b-6)
  holds(admin, /if\s*\(\s*drawn\s*!==\s*false\s*\|\|\s*!here\(\)\s*\)\s*App\.toast\(\s*words\s*\)/);
  holds(admin, /\bdone\(\s*here\s*,\s*'Settings saved\.'/);
  holds(employee, /\bACKNOWLEDGED\s*=\s*'Policy acknowledged\.'/);
  // changed on purpose (DOC2's part A): it read `if(drawn || !here())` - D11's C56b-2 made it `drawn!==false`; either
  // way the acknowledgement is a note once its page was drawn again, or left
  holds(employee, /if\s*\(\s*drawn(\s*!==\s*false)?\s*\|\|\s*!here\(\)\s*\)\s*App\.toast\(\s*ACKNOWLEDGED\s*\)/);
  expect(page).toContain("on their page (\"Settings saved.\", \"Policy acknowledged.\";");
  // said once its account left: only on the end screen, gone when a sign-in begins there (N1805 with N1817)
  holds(core, /state\.admin\s*\|\|\s*state\.empUser\s*\|\|\s*!view\(\)\.querySelector\(\s*'#'\s*\+\s*END_SCREEN\s*\)\s*\?\s*0\s*:\s*toast\(\s*msg\s*\)/);
  holds(core, /<h1>You are signed out<\/h1>/);
  holds(core, /function signInAgain\([^)]*\)\s*\{\s*entered\s*\+=\s*1;\s*toastsGo\(\)/);
  expect(page).toContain("comes as a note on the \"You are signed out\" screen and goes when **Sign in again** or "
    + "**Forgot password?** is pressed; it is shown nowhere else");
  // a Dismiss by a pointer moves no page (N1750)
  holds(core, /toastOut\(\s*x\.closest\(\s*'\.toast'\s*\)\s*,\s*ev\.detail\s*>\s*0\s*\)/);
  holds(core, /back\.focus\(\s*\{\s*preventScroll\s*:\s*byPointer\s*\}\s*\)/);
  expect(page).toContain("pressed with the mouse or a finger, it leaves the page where it is");
  // the short window: the stack in the page's flow, no room kept (A56-1) - the sheet's height, the script's own
  const short = one(read("css", "portal.css"), /@media\(max-height:(\d+)px\)\{\s*\.toasts\{position:static/);
  holds(core, new RegExp(`inFlow\\s*=\\s*window\\.matchMedia\\(\\s*'\\(max-height:\\s*${short}px\\)'\\s*\\)\\.matches`));
  expect(page).toContain(`In a window ${short} px tall or less`);
});

test("its caching is the server's: the page's own text files checked at every use, the answers never kept", () => {
  const server = readFileSync(join(process.cwd(), "..", "portal", "app", "middleware.py"), "utf-8");
  holds(server, /_REVALIDATE\s*=\s*\(\s*"\.html",\s*"\.js",\s*"\.css",\s*"\.webmanifest",?\s*\)/);
  holds(server, /return\s+path\s*==\s*"\/"\s+or\s+path\.endswith\(\s*_REVALIDATE\s*\)/);
  holds(server, /headers\.setdefault\(\s*"Cache-Control",\s*"no-store"\s*\)/);
  expect(page).toContain("to check the page, its scripts, its style sheet and its manifest with it before each use "
    + "(`Cache-Control: no-cache`) - its fonts and icons carry no such header and are kept as the browser chooses - "
    + "and never to keep its answers (`no-store`)");
});

// DOC2's part A - F8 (A56-2, N1959) and the text fields' focus look (N1804), each held to the file that sets it
test("its F8 and its focus ring: F8 to the newest Dismiss, said once a sign-in; one ring for every control", () => {
  const core = read("js", "core.js");
  // F8 alone, to the newest toast's Dismiss - not while the phone's drawer holds the page or a dialog is open
  holds(core, /ev\.key\s*!==\s*'F8'\s*\|\|\s*ev\.ctrlKey\s*\|\|\s*ev\.altKey\s*\|\|\s*ev\.shiftKey\s*\|\|\s*ev\.metaKey/);
  holds(core, /s\.closest\(\s*'\[inert\]'\s*\)\s*\|\|\s*document\.querySelector\(\s*'dialog\[open\]'\s*\)/);
  expect(page).toContain("F8 takes the focus to the newest note's Dismiss - not while the phone's menu or a dialog is "
    + "open");
  // the words said once: with the first note after the tab moved on - an account entering or leaving (toastsGo)
  const said = one(core, /\bF8_SAID\s*=\s*'([^']+)'/);
  holds(core, /function toastsGo\(\)\s*\{[^}]*\bf8Said\s*=\s*false/);
  expect(page).toContain(`a screen reader hears "${said}" after the first note of each sign-in`);
  // one ring, in the accent colour, for every control the keyboard reaches - a text field too, its border as well
  const css = read("css", "portal.css");
  holds(css, /(^|\})\s*:focus-visible\s*\{\s*outline:\s*2px solid var\(--accent\)/m);
  holds(css, /input:focus,\s*select:focus,\s*textarea:focus\s*\{\s*border-color:\s*var\(--accent\)\s*\}/);
  expect(css).not.toMatch(/(input|select|textarea):focus[^{]*\{[^}]*(box-shadow|outline)/);
  expect(page).toContain("Every button, link, scroll box and text field the keyboard reaches shows the same ring in "
    + "the accent colour, and a text field's border turns that colour too.");
});
