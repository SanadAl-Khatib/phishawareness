// Phase 8, the portal plan's item 19 for both apps (N1802): `docs/ACCESSIBILITY.md` is the accessibility statement of
// the console and the portal - its aim, how they were tested, what was not, the known limits, how to tell the project
// of a problem. Held here: its parts are there; every file of the repository it names as evidence exists (a test file
// renamed or gone fails here, not in a reader's hands); both guides and the README's list of documents lead to it.
// The documents are read as files. The documents' follow-up (DOC2, item a) adds: section 6 read by its parts - what
// the code relies on, what it uses where the browser allows it, what it does not need -, each style-sheet feature in
// EACH app's sheet (the code review's C56b-8 (a): the two were read joined), the console's `localStorage` held by what
// the code does without it (the security review's S56b-3); what jsdom's axe cannot judge (A56b-9); the numbers and
// rules of the known limits held to the code (A56b-10, C56b-4).
import axe from "axe-core";
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test, vi } from "vitest";
import { setSession } from "./api.js";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const STATEMENT = join(repo, "docs", "ACCESSIBILITY.md");
const statement = () => (existsSync(STATEMENT) ? readFileSync(STATEMENT, "utf-8") : "");
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");

test("the statement is there with its parts, and names its aim: WCAG 2.2, level AA", () => {
  const text = statement();
  for (const heading of ["## 1. The aim", "## 2. How it was tested", "## 3. What was not tested", "## 4. Known limits",
    "## 5. Telling the project of a problem"]) {
    expect(text, heading).toContain(`\n${heading}\n`);
  }
  expect(text.replace(/\s+/g, " ")).toContain("WCAG 2.2, level AA");
});

test("every file of the repository it names is there", () => {
  const named = [...statement().matchAll(/`((?:frontend|portal|backend|docs|\.github)\/[^`\s]+|[A-Z]+\.md)`/g)]
    .map((found) => found[1]);
  expect(named.length).toBeGreaterThan(12);
  for (const path of named) expect(existsSync(join(repo, ...path.split("/"))), path).toBe(true);
});

// Item 4, its section 6 "Supported browsers": each feature it says the code relies on is used by that code, and what
// it says is not needed is not used - so a feature dropped or added in the code fails here until the section follows.
// Read by its parts (DOC2): a feature moved from one part to another fails here too.
const sources = (dir, pattern) => readdirSync(join(repo, dir), { recursive: true }).map(String)
  .filter((file) => pattern.test(file) && !/\.test\.|(^|[\\/])test[\\/]/.test(file))
  .map((file) => readFileSync(join(repo, dir, file), "utf-8")).join("\n");
const CODE = {
  console: () => sources("frontend/src", /\.(js|jsx)$/) + read("frontend", "index.html") + read("frontend", "public",
    "theme-boot.js"),
  portal: () => sources("portal/app/static", /\.(js|html)$/),
};
// each app's own sheet (C56b-8 (a)): "Both apps" is held in each, never in the two joined
const SHEET = {
  console: () => read("frontend", "src", "styles.css"),
  portal: () => read("portal", "app", "static", "css", "portal.css"),
};
// what the code relies on: [the words in that part, the pattern in the code, whose code]
const RELIES_ON = [
  ["the `inert` attribute", /\binert\b/, ["console", "portal"]],
  ["`matchMedia`", /\bmatchMedia\(/, ["console", "portal"]],
  ["`prefers-color-scheme`", /prefers-color-scheme/, ["console", "portal"]],
  ["Unicode property escapes (`\\p{Nd}`", /\\p\{Nd\}/, ["console", "portal"]],
  ["`localStorage` - the account signed in is kept there", /localStorage\.setItem\("phish_session"/, ["console"]],
  ["`Intl.ListFormat`", /new Intl\.ListFormat\(/, ["console"]],
  ["`timeStyle` and `hourCycle`", /timeStyle: "short", hourCycle: "h23"/, ["console"]],
  ["`AbortController`", /new AbortController\(\)/, ["console"]],
  ["JavaScript modules", /<script type="module"/, ["console"]],
  ["`showModal()`", /\.showModal\(\)/, ["portal"]],
  ["`crypto.getRandomValues`", /crypto\.getRandomValues\(/, ["portal"]],
  ["`TextEncoder`", /new TextEncoder\(\)/, ["portal"]],
  ["`replaceChildren`", /\.replaceChildren\(/, ["portal"]],
  ["`toggleAttribute`", /\.toggleAttribute\(/, ["portal"]],
];
// what the code uses where the browser allows it: [the words in that part, the pattern, whose code]
const ALLOWED = [
  ["`localStorage` for choices", /localStorage\.(get|set)Item\(/, ["console", "portal"]],
  ["`sessionStorage`", /sessionStorage\.(get|set)Item\(/, ["portal"]],
  ["`navigator.clipboard`", /navigator\.clipboard\.writeText\(/, ["console", "portal"]],
  ["`ResizeObserver`", /typeof ResizeObserver === "undefined" \? null : new ResizeObserver\(/, ["console"]],
];
const IN_SHEETS = [["`:focus-visible`", /:focus-visible/], ["`prefers-reduced-motion`", /prefers-reduced-motion/],
  ["`forced-colors`", /forced-colors/], ["`position: sticky`", /position:\s*sticky/], ["`min()`", /\bmin\(/],
  ["`inset`", /\binset:/], ["`scroll-margin`", /scroll-margin/]];

// section 6 in its parts, its lines joined
function browsers() {
  const text = statement().replace(/\s+/g, " ");
  const at = (words) => {
    const found = text.indexOf(words);
    expect(found, words).toBeGreaterThan(-1);
    return found;
  };
  const start = at("## 6. Supported browsers");
  const relies = at("**What the code relies on.**");
  const allowed = at("**Used where the browser allows it:**");
  const needless = at("**Not needed:**");
  expect([start < relies, relies < allowed, allowed < needless]).toEqual([true, true, true]);
  return { relies: text.slice(relies, allowed), allowed: text.slice(allowed, needless), needless: text.slice(needless) };
}

test("its browsers: each feature it says the code relies on is used there, each it calls not needed is not", () => {
  expect(statement()).toContain("\n## 6. Supported browsers\n");
  const parts = browsers();
  const code = { console: CODE.console(), portal: CODE.portal() };
  for (const [rows, part] of [[RELIES_ON, parts.relies], [ALLOWED, parts.allowed]]) {
    for (const [words, pattern, apps] of rows) {
      expect(part, words).toContain(words);
      for (const app of apps) expect(code[app], `${words} in the ${app}`).toMatch(pattern);
    }
  }
  for (const [words, pattern] of IN_SHEETS) {
    expect(parts.relies, words).toContain(words);
    for (const app of ["console", "portal"]) expect(SHEET[app](), `${words} in the ${app}'s sheet`).toMatch(pattern);
  }
  // not needed - and not used
  expect(parts.needless).toContain("`crypto.subtle` (the portal works out the SHA-256 it needs itself");
  expect(code.portal + code.console).not.toMatch(/crypto\.subtle\./);
  expect(parts.needless).toContain("a service worker (neither app has one)");
  expect(code.portal + code.console).not.toMatch(/serviceWorker/);
  expect(parts.needless).toContain("`:has()` (neither style sheet uses it)");
  for (const app of ["console", "portal"]) expect(SHEET[app](), `:has( in the ${app}'s sheet`).not.toContain(":has(");
});

// S56b-3 = A56b-7: the console keeps the account signed in in `localStorage`, written there unguarded - where the
// browser refuses its storage the sign-in throws (CodeStep says the failure; the console does not open), and a tab
// with no stored account sends nothing (api.js `thisTabsAccount`)
test("the console cannot be signed in to without localStorage, as section 6 says", () => {
  const refuse = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("refused", "SecurityError");
  });
  try {
    expect(() => setSession({ email: "ann@example.test", role: "operator", tenant_id: "t1" })).toThrow("refused");
  } finally {
    refuse.mockRestore();
  }
  expect(browsers().relies).toContain("so without it the console cannot be signed in to");
});

// A56b-9: what the suites' axe cannot judge in jsdom, as section 2.1 says - a control whose name leaves out the words
// it shows (Label in Name, WCAG 2.5.3) is neither a violation nor a pass there (jsdom has no canvas: axe cannot
// measure); and both helpers count violations only
test("axe in jsdom cannot judge Label in Name, and the helpers count violations only", async () => {
  const box = document.createElement("main");
  box.innerHTML = '<button type="button" aria-label="Close the window">Open the report</button>';
  document.body.append(box);
  try {
    const found = await axe.run(box, { runOnly: { type: "rule", values: ["label-content-name-mismatch"] } });
    expect([found.violations, found.passes]).toEqual([[], []]);
  } finally {
    box.remove();
  }
  for (const helper of [["frontend", "src", "test", "axe.js"], ["portal", "spa-tests", "axe.js"]]) {
    expect(read(...helper), helper.join("/")).toMatch(/resultTypes: \["violations"\] \}\);\n\s+if \(violations\.length\)/);
  }
  expect(statement().replace(/\s+/g, " "))
    .toContain("or whether a control's name holds the words it shows (Label in Name, WCAG 2.5.3)");
});

// A56b-10 and C56b-4: the known limits' numbers and rules are the code's
test("its known limits are the code's: the short window, the console's top bar, Campaign alerts' failed mark", () => {
  const text = statement().replace(/\s+/g, " ");
  const limits = text.slice(text.indexOf("## 4. Known limits"), text.indexOf("## 5. Telling the project"));
  const consoleSheet = SHEET.console();
  const portalSheet = SHEET.portal();
  const short = /@media \(max-height: (\d+)px\) \{\s*\.toasts \{ position: static;/.exec(consoleSheet)?.[1];
  expect(portalSheet).toContain(`@media(max-height:${short}px){\n  .toasts{position:static;`);
  expect(limits).toContain(`In a window ${short} px tall or less`);
  const bar = /@media \(max-width: (\d+)px\) \{\s*\.topbar \{ position: static;/.exec(consoleSheet)?.[1];
  expect(consoleSheet).toMatch(/\.topbar \{[^}]*position: sticky; top: 0;/);
  expect(limits).toContain(`In a window wider than ${bar} px the console's top bar stays at the top`);
  const sticks = /@media\(max-width:760px\) and \(min-height:(\d+)px\)\{/.exec(portalSheet)?.[1];
  expect(limits).toContain(`The portal's bar scrolls away with the page in a window less than ${sticks} px tall.`);
  expect(read("frontend", "src", "components", "AlertsBell.jsx"))
    .toContain("markFail && markFail.read === read && markFail.opening === opening");
  expect(limits).toContain("When marking them as seen fails after the alerts were closed, nothing says so");
  // DOC2's part A: F8 reaches the notes in both apps now (the portal's A56-2)
  expect(read("frontend", "src", "components", "Toasts.jsx")).toMatch(/e\.key\s*!==\s*"F8"/);
  expect(read("portal", "app", "static", "js", "core.js")).toMatch(/ev\.key\s*!==\s*'F8'/);
  expect(limits).toContain("(in both apps F8 also takes the focus there)");
});

// DOC2's part A (A56b-8, C14's build): every copy button that cannot copy says so - the Integration tab's too, naming
// what to select - and what it would have copied stays on screen
test("its copy buttons: each that cannot copy says so, and the thing stays on screen to copy by hand", () => {
  const util = read("frontend", "src", "components", "integration", "util.jsx");
  expect(util).toMatch(/onSaid\(`Could not copy it - select the \$\{what\} and copy it yourself\.`\)/);
  const tab = read("frontend", "src", "components", "Integration.jsx");
  for (const what of ["address", "snippet", "value"]) expect(tab, what).toMatch(new RegExp(`what="${what}"`));
  expect(read("frontend", "src", "components", "TwoStepKey.jsx")).toContain("Could not copy it - select the key");
  expect(browsers().allowed).toContain("(a copy button that cannot copy says so, and the key, the codes, an address, "
    + "the landing-page snippet or a secret's new value stay on screen to copy by hand)");
});

// DOC3 (chat 57, DOC2's part B) - the sixth look (6 December): its paragraph in 2.2 - what it walked, what a stopped
// server left on screen (its A.7), what it did not walk - and its Part C table as it stands in its record (BEFORE = the
// audit of 28 November, AFTER = 6 December, each row with its source). The count of looks is the count of the dates it
// lists: a later look changes the number, adds its date and a paragraph of its own - nothing here.
const NUMBERS = { five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
const TIMES = { once: 1, twice: 2, "three times": 3 };
const ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"];
test("its looks: as many as the dates it lists, the last with a paragraph of its own; the sixth's Part C table", () => {
  const text = statement().replace(/\s+/g, " ");
  const looks = /\(28 November 2026\), and (\w+) looks followed its rounds \(([^)]+)\)/.exec(text);
  expect(looks, "the looks and their dates").not.toBeNull();
  const days = looks[2].split(/,\s+(?:and\s+)?|\s+and\s+/).map((day) => {
    const found = /^(?:(once|twice|three times) on )?\d{1,2} (?:November|December)$/.exec(day);
    expect(found, day).not.toBeNull();
    return TIMES[found[1] ?? "once"];
  });
  const count = NUMBERS[looks[1]];
  expect(days.reduce((sum, n) => sum + n, 0), looks[0]).toBe(count);
  expect(text).toMatch(new RegExp(`The ${ORDINALS[count - 1]} look \\(\\d{1,2} December\\)`));
  expect(text).not.toContain(`The ${ORDINALS[count]} look`);
  // the sixth look: Lighthouse again; what a stopped server leaves on screen; what it did not walk
  expect(text).toContain("Lighthouse 13.6.0 in the audit, the first two looks, the fifth and the sixth;");
  expect(text).toContain("from the browser's back-forward cache");
  expect(text).toContain("a reload showed Chrome's own error page");
  expect(text).toContain("It did not walk:");
  expect(text).not.toContain("Lighthouse on phone-sized screens");       // all ten are made now: not "not tested"
  // its Part C table: 18 rows, the audit's ten phone-sized runs among them, accessibility 100 on every row
  const rows = statement().split("\n").filter((line) => /^\| (console|portal) \|/.test(line));
  expect(rows).toHaveLength(18);
  for (const row of rows) {
    const [, , mode, preset, before, after, source] = row.split("|").slice(1, -1).map((cell) => cell.trim());
    expect(mode, row).toMatch(/^(navigation|snapshot)$/);
    expect(preset, row).toMatch(/^(mobile|desktop)$/);
    expect(before, row).toMatch(/^\d{2,3} \/ \d{2,3}$/);
    expect(after, row).toMatch(/^100 \/ \d{2,3}$/);
    expect(source, row).not.toBe("");
  }
  expect(rows.filter((row) => / \| mobile \| /.test(row))).toHaveLength(10);
});

// DOC3 - the last review (6 December, 2.3) and its Copy point as C15 built it (C-LAST-2 with A56c-7): each Copy of the
// console's Integration tab is named for what it copies, its word stays "Copy", and a line under it says what it did
test("its last review: each Copy of the Integration tab is named for what it copies, its word stays Copy", () => {
  const util = read("frontend", "src", "components", "integration", "util.jsx");
  expect(util).toMatch(/aria-label=\{`Copy \$\{name\}`\}/);
  expect(util).toMatch(/>Copy<\/button>/);
  expect(util).not.toMatch(/"Copied"|>Copied</);                         // the word no longer turns
  expect(util).toMatch(/onSaid\("Copied\."\)/);
  const tab = read("frontend", "src", "components", "Integration.jsx");
  for (const name of ["webhook address", "beacon address", "Landing-page snippet"]) {
    expect(tab, name).toMatch(new RegExp(`name="${name}"`));
  }
  expect(tab).toMatch(/what="value"\s+name=\{label\}/);
  expect(read("frontend", "src", "components", "integration", "ServiceTokensPanel.jsx"))
    .toMatch(/aria-label="Copy New service token"/);
  const text = statement().replace(/\s+/g, " ");
  expect(text).toContain("after each round of Phase 8, from 29 November to 6 December 2026;");
  expect(text).toContain("Each is now named for what it copies - \"Copy webhook address\", \"Copy beacon address\", "
    + "\"Copy Landing-page snippet\", \"Copy New service token\", and \"Copy\" with its secret's name for a value shown "
    + "once -, its word stays \"Copy\", and a line under it says what it did (\"Copied.\").");
});

// DOC3's last pass - the sixth look's defect fixed since (C16's N2183); the seventh look (6 December): its tool, its
// one defect B7-1 - CHANGED ON PURPOSE (chat 58): fixed since, no longer a known limit of section 4, held to the
// console's ScrollBox (a control the keyboard focuses in a table's box is brought wholly into its sight) - and what
// it did not check; the confirming review of the last fixes (2.3), held to both apps
test("its seventh look and the confirming review: the pane, B7-1 fixed since, the opener in both apps", () => {
  const text = statement().replace(/\s+/g, " ");
  expect(text).toContain("it found one new small defect, fixed since - in the console, an account link pasted");
  expect(text).toContain("the seventh used the desktop app's own browser pane");
  expect(text).toContain("It found one new small defect, fixed since: at phone widths, in the console's Manage > "
    + "Campaigns, Tab could leave a focused status control mostly outside its table's scroll box - never wholly "
    + "hidden; now a control the keyboard focuses in a table's box is brought wholly into its sight, the box alone "
    + "scrolling.");
  expect(text).toContain("It did not check:");
  const box = read("frontend", "src", "components", "ScrollBox.jsx");
  expect(box).toMatch(/export function intoSight\(box, el\)/);
  expect(box).toMatch(/onFocus=\{onFocus\}/);
  const limits = text.slice(text.indexOf("## 4. Known limits"), text.indexOf("## 5. Telling the project"));
  expect(limits).not.toContain("A focused control in a table's box on a phone");
  // the confirming review: the clicked button taken wherever the focus sits on something that holds it - both apps
  expect(read("frontend", "src", "components", "Dialog.jsx"))
    .toMatch(/clicked\?\.isConnected\s*&&\s*\(\s*!now\s*\|\|\s*now\.contains\(\s*clicked\s*\)\s*\)\s*\?\s*clicked\s*:\s*now/);
  const core = read("portal", "app", "static", "js", "core.js");
  expect(core)
    .toMatch(/clicked\s*&&\s*clicked\.isConnected\s*&&\s*\(\s*!now\s*\|\|\s*now\.contains\(\s*clicked\s*\)\s*\)\s*\?\s*clicked\s*:\s*now/);
  expect(core).toMatch(/downOn\s*=\s*virtualPointer\(\s*ev\s*\)\s*\?\s*null/);
  expect(core).toMatch(/\bregain\(\s*byPointer\s*\)/);
  expect(read("frontend", "src", "App.jsx")).toMatch(/\bwaitNo\b/);
  expect(text).toContain("Now the clicked button is taken wherever the focus sits on something that holds it, in "
    + "both apps.");
});

// Phase 8, the user's Gate 2 choice G1 (a and b, both apps - the portal's by its own builder, D14): what holds since
// the seventh look - a page given back from the back-forward cache is covered, it says when the server does not
// answer, a value shown once is not shown again; in the console the heading takes the focus (the code question's field
// when it shows) and the focus goes back when it goes; nothing under it is reached
test("since the seventh look: a page given back from the browser's cache is covered until the server confirms", () => {
  const text = statement().replace(/\s+/g, " ");
  const away = read("frontend", "src", "away.js");
  expect(text).toContain("Since the seventh look (the user's Gate 2 choice G1), a page of either app that the browser "
    + "gives back from its back-forward cache is covered until the server confirms the sign-in: a screen of its own "
    + "with the app's name, the heading \"Checking your sign-in\" and one sentence, heard;");
  // chat 59's fix round (changed on purpose): the ten seconds (N2403), the left page's way on (N2402) and no code
  // question above it (F58r-2), the line that takes the focus (F58r-1); its fourth round (changed on purpose): nothing
  // new said under the code question, in both apps (the console's N2413, the portal's F59b-3)
  expect(text).toContain("While the server does not answer - or has not answered within ten seconds - the cover says "
    + "so and offers \"Try again\"; while the code question shows, it says nothing new - that question is the server's "
    + "answer.");
  expect(away).toMatch(/if \(left \|\| at !== number \|\| !isCovered\(\) \|\| document\.querySelector\(SHOWN_OVER\)\) return;/);
  const core = read("portal", "app", "static", "js", "core.js");
  expect(core).toMatch(/function awayFailed\(text\)\{\s*if\(!away \|\| pause \|\|/);
  // the second fix round (changed on purpose): a set-up finished after the page was left (N2412); the heading's focus
  // from the leave on (N2416) and kept while covered (N2410), each sentence heard once (N2417), the line whenever a
  // value was dropped - in Integration the row's button (N2407, F59r-9); the fourth round (changed on purpose): while
  // its sign-out does not work, both apps' covers say the browser is still signed in to it (N2500, N2419)
  expect(text).toContain("a sign-in not finished or a link's page is not shown at all: \"This page was left\", "
    + "\"Start again\" - its sentence says the way on (for a link's page: the link in the e-mail again; for a set-up "
    + "the server finished after the page was left: that its recovery codes were never shown, and where to make new "
    + "ones - and, while signing it out again does not work, that this browser is still signed in to it), and no code "
    + "question shows above it.");
  for (const code of [away, core]) {
    expect(code.replace(/["'+\s]+/g, " ")).toContain("codes were never shown, and signing it out again did not work: "
      + "this browser is still signed in to that account. Sign in again, make new ones");
  }
  expect(text).toContain("In the console the cover's heading takes the focus as the page is left - the code "
    + "question's field instead, when it shows and holds it - and keeps it while the page is covered, each of the "
    + "cover's sentences heard once; when the cover goes, the focus goes to the line that now says a value shown once "
    + "is gone, whenever one was (in Integration: the row's button, which that line describes), and else back where "
    + "it was;");
  expect(away).toMatch(/takeFocus\(\); +\/\/ \.\.\. then the cover has it \(N2416\)/);
  expect(away).toMatch(/if \(line && !line\.closest\("\[inert\]"\)\) line\.focus\(\);/);
  expect(away).toContain('export const COVER_TITLE = "Checking your sign-in";');
  expect(away).toContain('const TRY_AGAIN = "Try again";');
  expect(text).toContain("from the browser's back-forward cache - the administrator's page with its data");   // history
  // chat 59's fourth round - the NVDA experiment's LX-4 (B8b-LN2-1, B8b-LN2-2): the console's cover a dialog named by
  // its heading, described by nothing; its sentence by its own line alone, written again a moment after a return
  expect(text).toContain("The console's cover is a dialog named by its heading, and its sentence has a line of its "
    + "own: at a return a screen reader is told that sentence once (the line is written again a moment after the page "
    + "is back), and the heading as the dialog's name as it moves on in the cover - never anything of the page hidden "
    + "under it.");
  expect(away).toMatch(/role: "alertdialog", "aria-modal": "true",\s+"aria-labelledby": "away-title" \}, box\);/);
  expect(away).not.toMatch(/aria-describedby/);
  expect(away).toContain("const SAY_AGAIN_MS = 100;");
  expect(away).toMatch(/cover\.text\.textContent = "";\n\s+again = setTimeout\(/);
});

test("both guides and the README's list of documents lead to it", () => {
  const link = "`docs/ACCESSIBILITY.md`";
  expect(read("docs", "Administration.md")).toContain(link);
  expect(read("docs", "PORTAL_GUIDE.md")).toContain(link);
  expect(read("README.md")).toMatch(/\n\| `docs\/ACCESSIBILITY\.md` \| [^|\n]+ \|\n/);
});
