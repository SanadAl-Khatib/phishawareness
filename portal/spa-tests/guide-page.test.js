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
const START = "## 2a. The page in a browser";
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
  expect(page).toContain(`In a window ${one(core, /matchMedia\('\(max-width: (\d+)px\)'\)/)} px wide or narrower `
    + "the rail is a drawer");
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
  // (a change with something left to do is said in the status line: chat 75, secret-typed-again.test.js)
  holds(admin, /if\s*\(\s*drawn\s*!==\s*false\s*\|\|\s*!here\(\)\s*\)\s*\{\s*if\s*\(\s*left\s*\)\s*App\.say\(\s*words\s*\);\s*else\s*App\.toast\(\s*words\s*\);\s*\}/);
  holds(admin, /\bdone\(\s*here\s*,\s*'Settings saved\.'/);
  holds(employee, /\bACKNOWLEDGED\s*=\s*'Policy acknowledged\.'/);
  // changed on purpose (DOC2's part A): it read `if(drawn || !here())` - D11's C56b-2 made it `drawn!==false`, and only
  // that is held, as the change's words above are (DOC3, the review's S57-3: `drawn` can be null - so `drawn ||` again
  // would be C56b-2 reverted)
  holds(employee, /if\s*\(\s*drawn\s*!==\s*false\s*\|\|\s*!here\(\)\s*\)\s*App\.toast\(\s*ACKNOWLEDGED\s*\)/);
  expect(page).toContain("say what a change did (\"Settings saved.\", \"Policy acknowledged.\"), on its own page or "
    + "wherever the person is when the answer comes.");
  // said once its account left: only on the end screen, gone when a sign-in begins there (N1805 with N1817)
  holds(core, /state\.admin\s*\|\|\s*state\.empUser\s*\|\|\s*!view\(\)\.querySelector\(\s*'#'\s*\+\s*END_SCREEN\s*\)\s*\?\s*0\s*:\s*toast\(\s*msg\s*\)/);
  holds(core, /<h1>You are signed out<\/h1>/);
  holds(core, /function signInAgain\([^)]*\)\s*\{\s*entered\s*\+=\s*1;\s*toastsGo\(\)/);
  expect(page).toContain("comes as a note on the \"You are signed out\" screen. It goes when **Sign in again** or "
    + "**Forgot password?** is pressed and is shown nowhere else");
  // a Dismiss by a pointer moves no page (N1750). Changed on purpose (DOC3, the baseline of 6 Dec 06:09): it read
  // `toastOut(x.closest('.toast'), ev.detail>0)` - since D12's N1969 a press is a pointer's only when a pointer went
  // down on that very button before its click (a key pressed meanwhile undoes it); a screen reader's press, a count
  // and no pointer, goes the keyboard's way
  // changed on purpose (DOC3's last pass, the baseline at b1d1544): it read `downOn=ev.target.closest('.toast-x')` -
  // D13's N2201 counts a virtual pointer's (TalkBack's) going down as none, and N2200 gives a pointer's press with
  // nowhere to go back to the screen's heading without scrolling (`regain(byPointer)`), never the page body
  holds(core, /downOn\s*=\s*virtualPointer\(\s*ev\s*\)\s*\?\s*null\s*:\s*ev\.target\.closest\(\s*'\.toast-x'\s*\)/);
  holds(core, /\bregain\(\s*byPointer\s*\);?\s*\}/);
  holds(core, /function regain\(\s*still\s*=\s*false\s*\)\s*\{\s*if\s*\(\s*drawerOpen\(\)\s*\)\s*intoDrawer\(\);\s*else\s*focusHeading\(\s*still\s*\);?\s*\}/);
  holds(core, /if\s*\(\s*still\s*\)\s*h\.focus\(\s*\{\s*preventScroll\s*:\s*true\s*\}\s*\);\s*else\s*h\.focus\(\);/);
  holds(core, /addEventListener\(\s*'keydown'\s*,\s*\(\)\s*=>\s*\{\s*downOn\s*=\s*null;?\s*\}\s*\)/);
  holds(core, /toastOut\(\s*x\.closest\(\s*'\.toast'\s*\)\s*,\s*x\s*===\s*downOn\s*\)/);
  holds(core, /back\.focus\(\s*\{\s*preventScroll\s*:\s*byPointer\s*\}\s*\)/);
  expect(page).toContain("A Dismiss pressed from the keyboard, or by a screen reader, puts the focus back where it "
    + "was before, or on the screen's heading; pressed with the mouse or a finger, it does the same without moving the "
    + "page.");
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
    + "(`Cache-Control: no-cache`) and never to keep its answers (`no-store`). The fonts and icons carry no such header "
    + "and are kept as the browser chooses.");
});

// DOC2's part A - F8 (A56-2, N1959) and the text fields' focus look (N1804), each held to the file that sets it
test("its F8 and its focus ring: F8 to the newest Dismiss, said once a sign-in; one ring for every control", () => {
  const core = read("js", "core.js");
  // F8 alone, to the newest toast's Dismiss - not while the phone's drawer holds the page or a dialog is open
  holds(core, /ev\.key\s*!==\s*'F8'\s*\|\|\s*ev\.ctrlKey\s*\|\|\s*ev\.altKey\s*\|\|\s*ev\.shiftKey\s*\|\|\s*ev\.metaKey/);
  // changed on purpose (DOC3, the baseline of 6 Dec 06:09): it read `s.closest('[inert]') || document.querySelector(
  // 'dialog[open]')` in the key's own test - since D12's N1970 that test is `f8Reaches`, asked by the key and by the
  // words (below)
  holds(core, /f8Reaches\s*=\s*\(\)\s*=>\s*!\$\(\s*'toasts'\s*\)\.closest\(\s*'\[inert\]'\s*\)\s*&&\s*!document\.querySelector\(\s*'dialog\[open\]'\s*\)/);
  holds(core, /if\s*\(\s*!x\s*\|\|\s*!f8Reaches\(\)\s*\)\s*return;/);
  expect(page).toContain("F8 takes the focus to the newest note's Dismiss, but not while the phone's menu or a dialog "
    + "is open.");
  // the words said once: with the first note after the tab moved on - an account entering or leaving (toastsGo)
  const said = one(core, /\bF8_SAID\s*=\s*'([^']+)'/);
  holds(core, /function toastsGo\(\)\s*\{[^}]*\bf8Said\s*=\s*false/);
  expect(page).toContain(`After the first note of each sign-in that comes while F8 can reach it, a screen reader also `
    + `hears "${said}"`);
  // one ring, in the accent colour, for every control the keyboard reaches - a text field too, its border as well
  const css = read("css", "portal.css");
  holds(css, /(^|\})\s*:focus-visible\s*\{\s*outline:\s*2px solid var\(--accent\)/m);
  holds(css, /input:focus,\s*select:focus,\s*textarea:focus\s*\{\s*border-color:\s*var\(--accent\)\s*\}/);
  expect(css).not.toMatch(/(input|select|textarea):focus[^{]*\{[^}]*(box-shadow|outline)/);
  expect(page).toContain("Every button, link, scroll box and text field the keyboard reaches shows the same ring in "
    + "the accent colour, and a text field's border turns that colour too.");
});

// DOC3 (chat 57, DOC2's part B) - D12's words: Run sync's line (N1964, N1965), F8's words as N1970 made them, the line
// under a control brought into view only while its control is in the window (N1968); and what a stopped server leaves
// on screen (the sixth look's A.7) - each held to the file that sets it
test("its Run sync line, its F8 words, the line under a control, and a stopped server", () => {
  const core = read("js", "core.js");
  const admin = read("js", "admin.js");
  // Run sync: what is left to do stays in the status line - those not synced counted last, then the server's own why
  // (its words, count by count: sync-says-who-left.test.js, sync-not-synced.test.js)
  for (const words of ["accounts closed", "accounts wait for a new password", "accounts linked to a new staff record",
    "not on the staff list and still open", "with another address in PhishAwareness", "waiting for an onboarding module",
    "PhishAwareness could not be asked about", "could not be synced"]) expect(admin, words).toContain(words);
  holds(admin, /if\s*\(\s*left\s*\)\s*App\.say\(\s*words\s*\);\s*else\s*App\.toast\(\s*words\s*\)/);
  const rem = readFileSync(join(process.cwd(), "..", "portal", "app", "remediation.py"), "utf-8");
  holds(rem, /NOT_SYNCED\s*=\s*\(\s*"A text for them holds a NUL character \(0x00\), which cannot be stored or used - the server log "\s*"says where\."\s*\)/);
  expect(guide).toContain("After **Run sync & escalation now** the portal says what the sync did: how many changes it "
    + "made, how many accounts it closed, how many wait for a new password (section 3) and how many it linked to a new "
    + "staff record. When all was done, that is a note. When something is left to do, it is the line at the top of the "
    + "page, which stays. That line also counts the people who are not on the staff list and still open (and says why), "
    + "who have another address in PhishAwareness, who wait for an onboarding module, whom PhishAwareness could not be "
    + "asked about, and who could not be synced.");
  expect(guide).toContain("The line then says why, in the server's own words (\"A text for them holds a NUL character "
    + "(0x00), which cannot be stored or used - the server log says where.\")");
  // F8's words go only with a note said where F8 can reach its Dismiss - not under a dialog or the phone's open menu
  holds(core, /f8Reaches\s*=\s*\(\)\s*=>\s*!\$\('toasts'\)\.closest\('\[inert\]'\)\s*&&\s*!document\.querySelector\('dialog\[open\]'\)/);
  holds(core, /function sentenceOf\(msg\)\s*\{\s*if\s*\(\s*f8Said\s*\|\|\s*!f8Reaches\(\)\s*\)\s*return msg;/);
  expect(page).toContain("but not while the phone's menu or a dialog is open. After the first note of each sign-in that "
    + "comes while F8 can reach it");
  // the line under a control: brought into view only when that control was in the window as the refusal came
  holds(core, /inWindow\s*=\s*\(el\)\s*=>\s*\{\s*const r\s*=\s*el\.getBoundingClientRect\(\);\s*return r\.top\s*<\s*window\.innerHeight\s*&&\s*r\.bottom\s*>\s*0;/);
  holds(core, /line\._near\s*=\s*inWindow\(\s*at\s*\)/);
  holds(core, /if\s*\(\s*line\s*&&\s*line\._near\s*&&/);
  expect(page).toContain("When a button's action is refused, the reason stands under that button too and the focus "
    + "stays where it is. That line is brought into sight if the button is in the window as the refusal comes; a person "
    + "who has scrolled away is not pulled back.");
  // a page of an account left (Gate 2's G1, D14): covered at every pagehide in the handler itself; back from the
  // back-forward cache covered again and asked at once; shown again only by the server's 200 to a question asked since
  // (no `unload` listener keeps the page out of that cache); a reload shows the browser's own error page
  holds(core, /window\.addEventListener\(\s*'pagehide'\s*,\s*\(\)\s*=>\s*\{\s*if\s*\(\s*!coverNow\(\)\s*\)\s*return;/);
  holds(core, /window\.addEventListener\(\s*'pageshow'\s*,\s*\(ev\)\s*=>\s*\{\s*if\s*\(\s*!ev\.persisted\s*\)\s*return;/);
  holds(core, /if\s*\(\s*no\s*===\s*awayNo\s*\)\s*uncover\(\s*true\s*\)/);
  holds(read("css", "portal.css"), /html\[data-away\] body \*\{visibility:hidden !important\}/);
  holds(read("index.html"), /<h2 id="away-h" tabindex="-1">Checking your sign-in<\/h2>/);
  for (const name of ["core.js", "employee.js", "admin.js", "start.js", "theme.js"]) {
    expect(read("js", name), name).not.toMatch(/addEventListener\(\s*['"]unload['"]/);
  }
  // ... and the server's yes shows it only while the page is in sight (chat 59, N2405)
  holds(core, /if\s*\(\s*back\s*&&\s*document\.visibilityState\s*!==\s*'visible'\s*\)\s*return;/);
  expect(page).toContain("A browser can keep a page that was left for another site and show it again with Back. An "
    + "account's page then comes back covered: \"Checking your sign-in\" hides it, all but the code to go on when the "
    + "server asks for it, until the server confirms that the person is still signed in. Only then, and only while the "
    + "page is in sight, is it shown as it was. A sign-in that ended meanwhile shows \"You are signed out\".");
  // G1b: the values shown once go at the return; a sign-in's set-up and a link's page are never shown again
  holds(core, /Emp\.dropOnce\(\)[^;]*;\s*if\s*\(\s*awayLeft\s*\)\s*\{\s*leftShown\(\);/);
  holds(read("js", "employee.js"), /const GONE='This was shown once and is not shown again after the page was left\.';/);
  holds(core, /LEFT_H='This page was left', LEFT_AGAIN='Start again';/);
  // chat 59: the line takes the focus (F58r-1); a link's page's own sentence (N2402); a late answer of a page left
  // for good draws nothing - a set-up's yes is signed out at once (S58-2); 10 seconds without an answer (N2403)
  holds(read("js", "employee.js"), /const goneHtml=\(text\)=>`<p tabindex="-1">/);
  holds(core, /if\s*\(\s*line\s*&&\s*line\.isConnected\s*&&\s*!drawerOpen\(\)\s*\)\s*line\.focus\(\);/);
  holds(core, /const LEFT_LINK='It is not shown again after you have left it\. To go on, open the link in your e-mail again\.';/);
  holds(core, /if\s*\(\s*awayLeft\s*&&\s*\(\s*back\s*\|\|\s*!fresh\s*\)\s*\)\s*return;/);
  holds(read("js", "employee.js"), /if\s*\(\s*r\.link\s*\|\|\s*r\.away\s*\)\s*\{\s*App\.leftSignedIn\(/);
  // chat 59's second round: the line takes the focus whatever had it (N2407); what pointed at the value goes with it
  // (B8-LA2-2); a set-up's late yes, signed out, makes the cover say its codes were never shown (N2412)
  holds(core, /if\s*\(\s*line\s*&&\s*line\.isConnected\s*&&\s*!drawerOpen\(\)\s*\)\s*line\.focus\(\);\s*else\s*awayBack\(\s*to\s*\);/);
  holds(read("js", "employee.js"), /querySelectorAll\(`\[data-for-once="\$\{box\.dataset\.once\}"\]`\)\)\s*at\.remove\(\);/);
  holds(read("js", "employee.js"), /<span data-for-once="key">In the new app, add an account and scan this QR code\. <\/span>/);
  holds(core, /const LEFT_CODES='It is not shown again after you have left it\. Two-step sign-in was set up, but its recovery codes '\s*\+'were never shown: sign in again and make new ones on the Two-step sign-in page\.';/);
  holds(read("js", "employee.js"), /const setUp=r\.away\s*&&\s*Array\.isArray\(d\.recovery_codes\);\s*const codes=\(\)=>\{\s*if\s*\(\s*setUp\s*\)\s*App\.codesNeverShown\(\);/);
  // chat 59's third round: only the new app's QR sentence goes with its key (N2542 - the fronts' F59b-6); a set-up's
  // late yes whose sign-out does not work: the cover says the browser is still signed in to it, tried again (N2419)
  expect(page).toContain("A value shown only once (an authenticator app's key, recovery codes) is not shown again. A "
    + "line in its place says how to get a new one and takes the focus when the page is shown again; the sentence that "
    + "asked to scan the new app's QR code goes with the key. The set-up of a sign-in and a link's page are not shown "
    + "again at all: the page says \"This page was left\", with **Start again**, and a link's page says to open the link "
    + "in the e-mail again. An answer that was on its way when they were left shows nothing. If it finished a set-up, "
    + "that sign-in is signed out again at once, and the cover says that its recovery codes were never shown and how to "
    + "make new ones. While that sign-out is refused or the portal cannot be reached (it is tried again), the cover "
    + "also says that this browser is still signed in to that account. When the server takes the request and never "
    + "answers it, the page goes on waiting, and the cover says nothing of the recovery codes or of the sign-in.");
  expect(page).not.toContain("the words that pointed at the value go with it");
  holds(core, /const LEFT_CODES_IN='[^;]*?signing it out again did not work: this browser is still signed in to that account\./);
  holds(core, /leftKept\(\);\s*leftLine\(\);\s*leftLater\(kind\);\s*if\s*\(\s*codes\s*\)\s*codesNeverShown\(\s*true\s*\);/);
  holds(core, /if\s*\(\s*l\.codes\s*&&\s*leftCodes\s*===\s*'in'\s*\)\s*codesNeverShown\(\);/);
  holds(read("js", "employee.js"), /App\.leftSignedIn\(\s*'employee',\s*d\.user\.id,\s*value,\s*setUp\s*\)/);
  // N2411 (the security review's S59-6 - not built; a limit, put to the user): Start again, or a load of the portal,
  // takes an unfinished sign-in up again with the same key until its time ends
  holds(core, /function startAgain\(\)\{[\s\S]*?Emp\.resume\(\);/);
  // (said whole once, in section 9a; section 2a leads there)
  expect(page).toContain("A sign-in that is not finished can still be taken up again in that browser (section 9a).");
  expect(guide).toContain("from an earlier try that was not finished, delete it, because its codes do not work. Until "
    + "the 30 minutes end, a sign-in not finished can be taken up again in that browser, by anyone at it, with **Start "
    + "again** on a page left or by loading the portal, and its set-up shows the same key.");
  // ... not said under the code to go on, whatever the reason (N2413 - the fronts' F59b-3)
  expect(page).toContain(`With the server stopped, or no answer within ${one(core, /const AWAY_WAIT_MS=(\d+)000;/)} `
    + "seconds, the page stays hidden, says that the sign-in could not be checked and offers **Try again**. It does not "
    + "say so while the code to go on is asked for, because that question is the server's answer. A reload shows the "
    + "browser's own error page.");
  holds(core, /function awayFailed\(text\)\{\s*if\s*\(\s*!away\s*\|\|\s*pause\s*\|\|/);
  expect(page).not.toContain("is shown as it was, with its data");
});
