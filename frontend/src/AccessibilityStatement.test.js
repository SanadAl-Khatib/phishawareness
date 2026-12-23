// Phase 8, the portal plan's item 19 for both apps (N1802): `docs/ACCESSIBILITY.md` is the accessibility statement of
// the console and the portal - its aim, how they were tested, what was not, the known limits, how to tell the project
// of a problem. Held here: its parts are there; every file of the repository it names as evidence exists (a test file
// renamed or gone fails here, not in a reader's hands); both guides and the README's list of documents lead to it.
// The documents are read as files. The documents' follow-up (DOC2, item a) adds: section 6 read by its parts - what
// the code relies on, what it uses where the browser allows it, what it does not need -, each style-sheet feature in
// EACH app's sheet (the code review's C56b-8 (a): the two were read joined), the console's `localStorage` held by what
// the code does without it (the security review's S56b-3); what jsdom's axe cannot judge (A56b-9); the numbers and
// rules of the known limits held to the code (A56b-10, C56b-4). Phase 11a (chat 75): the statement's text went through the
// humanizer skill, and every pin moved with its sentence; section 6's parts have headings of their own; the table's last
// column is the day of each run; new are the fields of a stored secret (section 4) and who made the looks and reviews.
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
  ["`localStorage`, where the account signed in is kept", /localStorage\.setItem\("phish_session"/, ["console"]],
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
  ["In both apps, `-webkit-text-security`",
    /STORED_SECRET ?= ?(?:\{ type: "text",[^}]*"data-secret": ""|'type="text"[^']*data-secret="")/, ["console", "portal"]],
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
  const relies = at("### What the code relies on");
  const allowed = at("### Used where the browser allows it");
  const needless = at("### Not needed");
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
  expect(limits).toContain("When marking campaign alerts as seen fails after the alerts were closed, nothing says so.");
  // DOC2's part A: F8 reaches the notes in both apps now (the portal's A56-2)
  expect(read("frontend", "src", "components", "Toasts.jsx")).toMatch(/e\.key\s*!==\s*"F8"/);
  expect(read("portal", "app", "static", "js", "core.js")).toMatch(/ev\.key\s*!==\s*'F8'/);
  expect(limits).toContain("(in both apps F8 also takes the focus there)");
  // chat 76, G29: three notes at most in both apps; the console never pushes one with Undo out
  expect(read("frontend", "src", "components", "Toasts.jsx")).toMatch(/\nconst MOST = 3;\n/);
  expect(read("frontend", "src", "components", "Toasts.jsx")).toContain("if (!next[i].undo) next.splice(i, 1);");
  expect(read("portal", "app", "static", "js", "core.js")).toMatch(/const TOASTS_MOST=3,/);
  expect(limits).toContain("Both apps show three notes at most. A fourth takes the place of the oldest, in the console of the "
    + "oldest without Undo, whether it was read or not.");
  // ... and the portal's two fields of a stored secret (G30)
  const admin = read("portal", "app", "static", "js", "admin.js");
  expect(admin.match(/<input id="(?:tHVal|sToken)" \$\{STORED_SECRET\}/g)).toHaveLength(2);
  expect(admin.match(/\$\{STORED_SECRET\}/g)).toHaveLength(2);
  expect(portalSheet).toContain("input[data-secret]{-webkit-text-security:disc}");
  expect(limits).toContain("The header value on Ticketing and the service token on Settings are text fields drawn as dots too, "
    + "as in the console. A screen reader reads aloud what is typed there.");
  // Phase 11a: the fields of a stored secret are text fields drawn as dots (the final security review, screens-5), so a
  // screen reader reads them aloud - each of the four, and no other
  expect(limits).toContain("The fields for a stored secret (the Claude key, the GoPhish API key, the Entra client secret and "
    + "the LDAP bind password) are text fields drawn as dots, so that the browser does not offer to save the secret. A screen "
    + "reader reads aloud what is typed there, as in any text field.");
  expect(consoleSheet).toContain("input[data-secret] { -webkit-text-security: disc; }");
  const fields = (...path) => (read("frontend", "src", "components", ...path).match(/\{\.\.\.STORED_SECRET\}/g) ?? []).length;
  expect([fields("AIProvider.jsx"), fields("integration", "GoPhishSyncPanel.jsx"), fields("integration", "DirectoryPanel.jsx"),
    (CODE.console().match(/\{\.\.\.STORED_SECRET\}/g) ?? []).length]).toEqual([1, 1, 2, 4]);
});

// DOC2's part A (A56b-8, C14's build): every copy button that cannot copy says so - the Integration tab's too, naming
// what to select - and what it would have copied stays on screen
test("its copy buttons: each that cannot copy says so, and the thing stays on screen to copy by hand", () => {
  const util = read("frontend", "src", "components", "integration", "util.jsx");
  expect(util).toMatch(/onSaid\(`Could not copy it - select the \$\{what\} and copy it yourself\.`\)/);
  const tab = read("frontend", "src", "components", "Integration.jsx");
  for (const what of ["address", "snippet", "value"]) expect(tab, what).toMatch(new RegExp(`what="${what}"`));
  expect(read("frontend", "src", "components", "TwoStepKey.jsx")).toContain("Could not copy it - select the key");
  expect(browsers().allowed).toContain("a copy button that cannot copy says so, and the key, the codes, an address, "
    + "the landing-page snippet or a secret's new value stay on screen to copy by hand.");
});

// DOC3 (chat 57, DOC2's part B) - the sixth look (6 December): its paragraph in 2.2 - what it walked, what a stopped
// server left on screen (its A.7), what it did not walk - and its Part C table as it stands in its record (BEFORE = the
// audit of 28 November, AFTER = 6 December, each row with its source). The count of looks is the count of the dates it
// lists: a later look changes the number, adds its date and a paragraph of its own - nothing here. CHANGED ON PURPOSE
// (chat 60, the manager's N2669 and N2701): a look's date may span two days - the eighth, in four parts, is dated
// "11-12 December" -, in the list of dates and in its paragraph's name alike
const NUMBERS = { five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
const TIMES = { once: 1, twice: 2, "three times": 3 };
const ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"];
test("its looks: as many as the dates it lists, the last with a paragraph of its own; the sixth's Part C table", () => {
  const text = statement().replace(/\s+/g, " ");
  const looks = /\(28 November 2026\), and (\w+) looks followed the rounds of work \(([^)]+)\)/.exec(text);
  expect(looks, "the looks and their dates").not.toBeNull();
  const days = looks[2].split(/,\s+(?:and\s+)?|\s+and\s+/).map((day) => {
    const found = /^(?:(once|twice|three times) on )?\d{1,2}(?:-\d{1,2})? (?:November|December)$/.exec(day);
    expect(found, day).not.toBeNull();
    return TIMES[found[1] ?? "once"];
  });
  const count = NUMBERS[looks[1]];
  expect(days.reduce((sum, n) => sum + n, 0), looks[0]).toBe(count);
  expect(text).toMatch(new RegExp(`The ${ORDINALS[count - 1]} look \\(\\d{1,2}(?:-\\d{1,2})? December\\)`));
  expect(text).not.toContain(`The ${ORDINALS[count]} look`);
  // the sixth look: Lighthouse again; what a stopped server leaves on screen; what it did not walk
  expect(text).toContain("Lighthouse 13.6.0, in the audit, the first two looks, the fifth and the sixth;");
  expect(text).toContain("from the browser's back-forward cache");
  expect(text).toContain("A reload showed Chrome's own error page in both apps.");
  expect(text).toContain("It did not walk:");
  expect(text).not.toContain("Lighthouse on phone-sized screens");       // all ten are made now: not "not tested"
  // its Part C table: 18 rows, the audit's ten phone-sized runs among them, accessibility 100 on every row
  const rows = statement().split("\n").filter((line) => /^\| (console|portal) \|/.test(line));
  expect(rows).toHaveLength(18);
  for (const row of rows) {
    const [, , mode, preset, before, after, day] = row.split("|").slice(1, -1).map((cell) => cell.trim());
    expect(mode, row).toMatch(/^(navigation|snapshot)$/);
    expect(preset, row).toMatch(/^(mobile|desktop)$/);
    expect(before, row).toMatch(/^\d{2,3} \/ \d{2,3}$/);
    expect(after, row).toMatch(/^100 \/ \d{2,3}$/);
    expect(day, row).toMatch(/^[56] December$/);
  }
  expect(rows.filter((row) => / \| mobile \| /.test(row))).toHaveLength(10);
  // the two rows that the sixth look took from the fifth, and what the table's two numbers are
  expect(rows.filter((row) => row.endsWith("| 5 December |"))).toHaveLength(2);
  expect(text).toContain("(at commit `ff0c526`; two rows are from the fifth look). In each pair the first number is Lighthouse's "
    + "accessibility score and the second its best-practices score. Accessibility is 100 on every row, and no score fell.");
});

// DOC3 - a later review (6 December, 2.3) and its Copy point as C15 built it (C-LAST-2 with A56c-7): each Copy of the
// console's Integration tab is named for what it copies, its word stays "Copy", and a line under it says what it did
test("its later review: each Copy of the Integration tab is named for what it copies, its word stays Copy", () => {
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
  // CHANGED ON PURPOSE (chat 60, N2702): the front ends' reviewer read the rounds of 11 and 12 December too; the last
  // two rounds of fixes were read by no reviewer
  expect(text).toContain("after each round of the redesign but its last two, from 29 November to 12 December 2026.");
  expect(text).toContain("Each is now named for what it copies (\"Copy webhook address\", \"Copy beacon address\", \"Copy "
      + "Landing-page snippet\", \"Copy New service token\", and \"Copy\" with its secret's name for a value shown "
      + "once). Its word stays \"Copy\", and a line under it says what it did (\"Copied.\").");
});

// DOC3's last pass - the sixth look's defect fixed since (C16's N2183); the seventh look (6 December): its tool, its
// one defect B7-1 - CHANGED ON PURPOSE (chat 58): fixed since, no longer a known limit of section 4, held to the
// console's ScrollBox (a control the keyboard focuses in a table's box is brought wholly into its sight) - and what
// it did not check; the confirming review of the last fixes (2.3), held to both apps
test("its seventh look and the confirming review: the pane, B7-1 fixed since, the opener in both apps", () => {
  const text = statement().replace(/\s+/g, " ");
  expect(text).toContain("It found one new small defect, fixed since. In the console, an account link pasted");
  expect(text).toContain("The seventh used the browser pane of the coding tool's desktop app (Chromium).");
  expect(text).toContain("It found one new small defect, fixed since. At phone widths, in the console's Manage > Campaigns, Tab could "
      + "leave a focused status control mostly outside its table's scroll box, though never wholly hidden. Now a "
      + "control that the keyboard focuses in a table's box is brought wholly into sight, and only the box scrolls.");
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
  expect(text).toContain("Now the clicked button is taken wherever the focus sits on something that holds it, in both apps.");
});

// Phase 8, the user's Gate 2 choice G1 (a and b, both apps - the portal's by its own builder, D14): what holds since
// the seventh look - a page given back from the back-forward cache is covered, it says when the server does not
// answer, a value shown once is not shown again; in the console the heading takes the focus (the code question's field
// when it shows) and the focus goes back when it goes; nothing under it is reached
test("since the seventh look: a page given back from the browser's cache is covered until the server confirms", () => {
  const text = statement().replace(/\s+/g, " ");
  const away = read("frontend", "src", "away.js");
  expect(text).toContain("Since the seventh look both apps cover such a page until the server confirms the sign-in. The cover is a "
      + "screen of its own with the app's name, the heading \"Checking your sign-in\" and one sentence, which a "
      + "screen reader is told.");
  // chat 59's fix round (changed on purpose): the ten seconds (N2403), the left page's way on (N2402) and no code
  // question above it (F58r-2), the line that takes the focus (F58r-1); its fourth round (changed on purpose): nothing
  // new said under the code question, in both apps (the console's N2413, the portal's F59b-3)
  expect(text).toContain("While the server does not answer, or has not answered within ten seconds, the cover says so and offers "
      + "\"Try again\". While the code question shows, the cover says nothing new, because that question is the "
      + "server's answer.");
  expect(away).toMatch(/if \(left \|\| at !== number \|\| !isCovered\(\) \|\| document\.querySelector\(SHOWN_OVER\)\) return;/);
  const core = read("portal", "app", "static", "js", "core.js");
  expect(core).toMatch(/function awayFailed\(text\)\{\s*if\(!away \|\| pause \|\|/);
  // the second fix round (changed on purpose): a set-up finished after the page was left (N2412); the heading's focus
  // from the leave on (N2416) and kept while covered (N2410), each sentence heard once (N2417), the line whenever a
  // value was dropped - in Integration the row's button (N2407, F59r-9); the fourth round (changed on purpose): while
  // its sign-out does not work, both apps' covers say the browser is still signed in to it (N2500, N2419)
  expect(text).toContain("A sign-in that was not finished, or the page of an emailed link, is not shown at all. The cover then says "
      + "\"This page was left\", offers \"Start again\", and its sentence says the way on. For a link's page that "
      + "is the link in the email again. For a set-up that the server finished after the page was left, it says "
      + "that its recovery codes were never shown and where to make new ones, and, while signing it out again does "
      + "not work, that this browser is still signed in to it. No code question shows above this cover.");
  for (const code of [away, core]) {
    expect(code.replace(/["'+\s]+/g, " ")).toContain("codes were never shown, and signing it out again did not work: "
      + "this browser is still signed in to that account. Sign in again, make new ones");
  }
  expect(text).toContain("In the console the cover's heading takes the focus as the page is left. (When the code question shows and "
      + "holds the focus, its field takes it instead.) The heading keeps it while the page is covered, and each of "
      + "the cover's sentences is heard once. When the cover goes and a value shown once is gone, the focus goes "
      + "to the line that says so, or in Integration to the row's button, which that line describes. Otherwise it "
      + "goes back where it was.");
  expect(away).toMatch(/takeFocus\(\); +\/\/ \.\.\. then the cover has it \(N2416\)/);
  expect(away).toMatch(/if \(line && !line\.closest\("\[inert\]"\)\) line\.focus\(\);/);
  expect(away).toContain('export const COVER_TITLE = "Checking your sign-in";');
  expect(away).toContain('const TRY_AGAIN = "Try again";');
  expect(text).toContain("from the browser's back-forward cache, the administrator's page with its data too.");   // history
  // chat 59's fourth round - the NVDA experiment's LX-4 (B8b-LN2-1, B8b-LN2-2): the console's cover a dialog named by
  // its heading, described by nothing; its sentence by its own line alone, written again a moment after a return
  expect(text).toContain("The console's cover is a dialog named by its heading, and its sentence has a line of its own. At a return a "
      + "screen reader is told that sentence once (the line is written again a moment after the page is back), "
      + "then the heading, as the dialog's name, when it moves on in the cover. It is told nothing of the page "
      + "underneath.");
  expect(away).toMatch(/role: "alertdialog", "aria-modal": "true",\s+"aria-labelledby": "away-title" \}, box\);/);
  expect(away).not.toMatch(/aria-describedby/);
  expect(away).toContain("const SAY_AGAIN_MS = 100;");
  expect(away).toMatch(/cover\.text\.textContent = "";\n\s+again = setTimeout\(/);
});

// Chat 60 (C23; the manager's N2700-N2703): the looks of 11-12 December are ONE eighth look in four parts (N2701) -
// the look itself (`browser_p8_after8.md`), a re-look (`after8b`), an NVDA experiment that put candidate cures into
// the running console by script and measured each against the console as it then was (`after8c`), and an NVDA confirm
// of the cure as built (`after8d`). Held here as written: its count and browsers in 2.2's opening; one pointer from the
// paragraph "Since the seventh look"; its own paragraph - what it walked, how the screen reader was used (silent, its
// log, the developer tools' keys, Chrome only, no screen walked), what it found and what became of it, and every point
// of the Gate 2 page's decision X it did not check, with what its record adds (chat 60's review: T60-1..7, F60-3)
const EIGHTH = [
  "and eight looks followed the rounds of work (28 November, twice on 29 November, twice on 5 December, twice on "
    + "6 December, and 11-12 December).",
  "The seventh used the browser pane of the coding tool's desktop app (Chromium). The eighth used Chrome 158 "
    + "through its developer tools, Mozilla Firefox 162 on Windows, and the NVDA screen reader 2026.3 with Chrome. "
    + "The audit and the first seven looks checked:",
  "The eighth look tried the cover in Chrome and in Firefox, and with a screen reader in Chrome. Section 4 says "
    + "where the cover falls short.",
  "#### The eighth look (11-12 December) It looked at the cover in real browsers, in four parts: 1. the look "
    + "itself, after the cover's first round of fixes, in the night of 11 to 12 December; 2. a repeat after the "
    + "second round; 3. an experiment with the screen reader, which put possible cures into the running console by "
    + "script and measured each against the console as it then was; 4. a last check, with the screen reader, of "
    + "the cure as built. The last three were on 12 December.",
  "The tools were Google Chrome 158 through its developer tools, Mozilla Firefox 162 on Windows, driven through "
    + "its remote-control protocol and unpacked in a folder, and the NVDA screen reader 2026.3 with Chrome, a "
    + "portable copy. Neither Firefox nor NVDA was installed.",
  "In Chrome and in Firefox it walked the cover of both apps on real returns from the back-forward cache. The "
    + "page was covered as it came back, and nothing of it showed before the server's answer. Then it stood as it "
    + "had been, with its scroll and its focus, and in Chrome with the phone's open menu and a dialog left open. "
    + "With the server stopped the cover said so and offered \"Try again\". A page left for good said the sentence "
    + "of its kind.",
  "In Firefox the console's pages came back from that cache only once the look had closed, in the page, the "
    + "live-reload connection of the console's development server, which the looks used (section 3). Firefox keeps "
    + "no page with that connection open, and a built console has none.",
  "In Firefox it also tried three of the console's dialogs and five of the portal's, opened by a real mouse "
    + "click (2.3), the portal's Dismiss by mouse and by key, the tables' scroll boxes, and an organisation "
    + "address refused twice in a row.",
  "The screen reader was used with Chrome only, and only on these points: in both apps the cover at a return and "
    + "as it went, with no answer from the server and at \"Try again\", and the line left where a value shown once "
    + "was; in the console also a page left for good, the code question above the cover and an organisation "
    + "address refused twice. No screen of the apps was walked with it.",
  "NVDA ran with no voice. What it would have said was read from its log, which holds what it sent to speech and "
    + "not what a real voice would have cut short.",
  "Its keys were sent by the browser's developer tools, so they reached the page and not NVDA's own keyboard "
    + "handling. NVDA's own reading keys were not used, and what it said came from the focus and from the pages' "
    + "live regions.",
  "- The look itself found nine defects. One was of medium weight: at a return NVDA said the control that had "
    + "the focus on the hidden page, a person's name, before the console's cover. The next round fixed all of them "
    + "but a short noise (section 4).",
  "- The repeat found them fixed except that one, which had only moved: NVDA now said that control at the first "
    + "key under the cover, from its own memory of the page.",
  "It found four more small defects. In one, the console's checking cover showed a \"Try again\" that it had "
    + "marked as hidden. A rule of the style sheet beat that mark, and jsdom applies no style rules, so every test "
    + "had seen it hidden.",
  "- The experiment measured seven possible cures with NVDA's log. The four that put the focus inside a dialog "
    + "cured the defect. The three that only took the page out of what a screen reader reads did not.",
  "- The cure built from it is the console's cover as a dialog. In the last check NVDA said nothing of the page "
    + "at the first key under the cover, and \"Try again\" no longer shows while the cover checks. What is left is "
    + "in section 4.",
  "It did not check: - NVDA with Firefox, where the cover takes the focus only as the page comes back, so what a "
    + "screen reader says there may differ; the screen readers JAWS, VoiceOver and TalkBack; Safari and Microsoft "
    + "Edge;",
  "- a phone. A phone's browser may take a page as left when a person only switches to their authenticator app. "
    + "If one does, the set-up comes back as \"This page was left\", and \"Start again\" brings it back;",
  "- a real F5 under the cover in Chrome (in Firefox it reloads the page); a tab truly in the background (only "
    + "simulated); the code question on a really new network (checked on a staged one); a finger's tap on a "
    + "table's control (the looks' tools send only a mouse press);",
  "- the portal administrator's \"Mark as reviewed?\" opened by a mouse click in Firefox (nothing waited for "
    + "review then); what a screen reader is told of the portal's cover under the code question and for a page "
    + "left for good (only the console's was heard there); - the cover as the last fixes left it, in Firefox (the "
    + "last two parts used Chrome only); the question \"Still there?\", asked before an idle sign-in ends, above "
    + "the cover; and some points that its time did not reach.",
];
test("its eighth look (11-12 December): four parts, its browsers, its screen reader, what it did not check", () => {
  const text = statement().replace(/\s+/g, " ");
  for (const words of EIGHTH) expect(text, words).toContain(words);
});

// ... and where the statement said what the record of 11-12 December made untrue (N2700): never again - each now says
// what was seen where, held as written - 2.3 (the reviews: the opener and Dismiss seen in Firefox on Windows, not the
// case they were about; the front ends' reviewer's three readings; no review of the last two rounds), section 3 (a
// screen reader, other browsers, phones) and section 6 (looked at, not looked at)
const SEEN = {
  reviews: [
    "A review of 6 December found one point of medium weight and six small ones, all fixed in the code. The "
      + "medium one: in the console, a dialog opened by a click in Safari (on a Mac or an iPhone) or in Firefox on "
      + "macOS gave the focus back to the view's name when it closed, not to the button clicked.",
    "Only the medium point was seen in Firefox. In Firefox 162 on Windows the eighth look opened three of the "
      + "console's dialogs by a real mouse click, and each gave the focus back to the button clicked. But Firefox "
      + "on Windows gives a clicked button the focus itself, so that look does not show the case the point was "
      + "about (Safari, and Firefox on macOS). None of the seven was seen in Safari or with a screen reader "
      + "(section 3).",
    "In Firefox 162 on Windows the eighth look also opened five of the portal's dialogs by a real mouse click, "
      + "and each gave the focus back to the button clicked, for the reason above and not in the case of the "
      + "medium point. A note's Dismiss in the portal, by mouse and by key, left the focus where it had been, "
      + "never on the page body. A screen reader's press of it was not tried, and the console's waits for a view's "
      + "name were not looked at. None of these points was seen in Safari or with a screen reader.",
    "A reviewer for the front ends (React, the plain scripts and accessibility against WCAG 2.2, level AA) then "
      + "read the round that built the cover, with the fixes of that last review (6 December, in the evening; it "
      + "found nothing in those fixes), and the cover's first two rounds of fixes (11 and 12 December):",
    "- In the cover's round it found one point of medium weight. In both apps the line in the place of a value "
      + "shown once was not heard after a return, and the focus that had been in what was dropped went to the "
      + "view's name. It also found seven small ones, among them \"Try again\" making a screen reader read the "
      + "cover's sentence twice and a finger's tap taken for the keyboard in a table's box, and a question about "
      + "phones that no look has answered (section 3).",
    "- In the first round of fixes it found two of medium weight. In the portal that line was still not heard "
      + "when the focus was where the screen itself had put it, and in the console a set-up's answer that came "
      + "after its page had been left still signed the browser in. It also found six small ones, among them the "
      + "focus left on a hidden control while the cover said the server did not answer, and a question that the "
      + "eighth look answered: NVDA, in Chrome, reads a focused status line.",
    "- In the second it found six small ones, among them a page left for good whose heading was written again at "
      + "a return, which a screen reader may say again, and the focus falling to the page body as the code "
      + "question closed.",
    "What each review found went into the next round of fixes.",
    "No review read the third and fourth rounds of fixes (12 December). The fourth was heard with the screen "
      + "reader in the console as built instead, in the last check of the eighth look (2.2).",
  ],
  untested: [
    "- What changed on the other screens after 12 December 2026, for example the download of a policy's document "
      + "in the portal. The automated tests of section 2.1 run on these screens; no look and no accessibility "
      + "review followed.",
    "- A screen reader in a person's hands. No test or look put one in a person's hands, on either app. Only the "
      + "eighth look ran a screen reader: NVDA 2026.3, with no voice, its keys sent by the browser's developer "
      + "tools, in Chrome, on the cover and a few other points (2.2). JAWS, VoiceOver and TalkBack were not used, "
      + "nor NVDA with Firefox. The rest of what a screen reader gets was judged from the accessibility tree and "
      + "the code.",
    "- Other browsers. The audit and every look but the seventh used Chrome; the seventh used the coding tool's "
      + "browser pane (Chromium). Firefox 162 on Windows was used in the eighth look only, for the cover and the "
      + "other points it names (2.2). Safari and Microsoft Edge were not used, nor any browser on macOS.",
    "- Real phones and tablets. No real device was used; touch was emulated in Chrome, in the walks through the "
      + "console. So it is not known whether a phone's browser takes a page as left when a person only switches to "
      + "their authenticator app. If one does, the set-up comes back as \"This page was left\", and \"Start "
      + "again\" brings it back. No finger's tap on a table's control was tried: the looks' tools send only a "
      + "mouse press.",
  ],
  browsers: [
    "The seventh used the coding tool's browser pane (Chromium), at real widths. The eighth used Chrome 158 and "
      + "Mozilla Firefox 162 on Windows, for the cover and the other points it names, Chrome also with the NVDA "
      + "screen reader.",
    "Not looked at: Safari, Microsoft Edge, any browser on macOS, and any browser on a real phone or tablet. "
      + "Nothing here says that they work or that they fail: no look used them.",
  ],
};
// GONE's last phrase (chat 60, the manager's N2705): section 3's old first sentence said more than the record can
// show - the record shows what its tests and its looks did, not what every person ever did
const GONE = ["No look used a screen reader", "Only Chrome was used", "not installed on the computer",
  "Safari, Firefox or", "Not looked at: Firefox", "The last review (6 December)", "No person has used one"];
test("what the looks of 11-12 December made untrue is gone; 2.3, sections 3 and 6 say what was seen where", () => {
  const text = statement().replace(/\s+/g, " ");
  for (const gone of GONE) expect(text, gone).not.toContain(gone);
  const part = (from, to) => text.slice(text.indexOf(from), text.indexOf(to));
  const where = {
    reviews: part("### 2.3 By reading the code", "## 3. What was not tested"),
    untested: part("## 3. What was not tested", "## 4. Known limits"),
    browsers: part("## 6. Supported browsers", "### What the code relies on"),
  };
  for (const [name, sentences] of Object.entries(SEEN)) {
    expect(where[name].length, name).toBeGreaterThan(100);
    for (const words of sentences) expect(where[name], words).toContain(words);
  }
});

// ... and section 4: the limits the eighth look found, as written, each HELD TO THE CODE where the code decides it (a
// limit that only the screen reader's log proves is held as words): (a) the cover's heading at a return - the console's
// cover a dialog named by its heading, described by nothing, its sentence by its status line, the heading focused since
// the pagehide; the portal's a dialog named by the product's line, raised at the pagehide; (b) a left page's first
// return - its line not written again; (c) the code question open as the page was left - no focus moved, nothing
// written; (d) the place gone - the view's first heading; (e) no Tab stop while it checks; (f) the focus put on the
// cover again as the page comes back, in both apps; (g) the portal's sentence inside its dialog; (h) words only
const LIMITS = [
  "- In both apps, in Chrome, NVDA says the cover's sentence at a return but not its heading. (The next two "
    + "limits differ; the portal's cover was not measured under the code question or for a page left for good.) In "
    + "the console the heading comes as the dialog's name when the person moves on to the cover's button.",
  "- In the console, at the first return to a page left for good, NVDA reads the cover by itself: the eighth "
    + "look heard the heading four times and the first half of its sentence once, not the way on (\"Start again to "
    + "go on.\"). At a later return it heard the sentence once.",
  "- In the console, when the code question was open as the page was left, the return is not announced: NVDA "
    + "said nothing until a key was pressed (the look watched 15 seconds of that silence).",
  "- In the console, after the right code is typed under the cover, the cover's sentence is not said. NVDA gets "
    + "only a bare \"dialog\" and \"heading, level 1\", and the focus goes to the view's heading, not back where "
    + "it was before the question.",
  "- In the console, while the cover checks it has nothing that Tab can reach, so Tab goes to the browser's own "
    + "bar. When the page comes back, NVDA then says nothing of it until the person comes back into the page.",
  "- In both apps, Firefox does not let a page move its focus while it is being left. The page goes into the "
    + "back-forward cache with the focus on the control under the cover, and the cover takes it as the page comes "
    + "back. What a screen reader says there was not measured.",
  "- In the portal, after a return with no answer, the first Tab makes NVDA say that sentence a second time, as "
    + "the text of the dialog that the focus enters.",
  "- In both apps, a cover that the server answers at once goes before a screen reader has read it. At a return "
    + "NVDA now says nothing of it. When \"Try again\" is answered at once it still says a bare \"heading, level "
    + "2\" in the portal. In the console it said a stray \"blank\" as the page came back after \"Try again\", once "
    + "in the experiment, with a possible cure in the page, and once in the last check.",
];
test("its known limits of the cover, as the eighth look found them - held to the code where the code decides", () => {
  const text = statement().replace(/\s+/g, " ");
  const limits = text.slice(text.indexOf("## 4. Known limits"), text.indexOf("## 5. Telling the project"));
  for (const words of LIMITS) expect(limits, words).toContain(words);
  const away = read("frontend", "src", "away.js");
  const core = read("portal", "app", "static", "js", "core.js");
  // (a)
  expect(away).toMatch(/role: "alertdialog", "aria-modal": "true",\s+"aria-labelledby": "away-title" \}, box\);/);
  expect(away).not.toMatch(/aria-describedby/);
  expect(away).toMatch(/cover\.text\.textContent = "";\n\s+again = setTimeout\(/);
  expect(away).toMatch(/takeFocus\(\); +\/\/ \.\.\. then the cover has it \(N2416\)/);
  const page = read("portal", "app", "static", "index.html");
  const from = page.indexOf('<dialog id="away"');
  const dialog = page.slice(from, page.indexOf("</dialog>", from));
  expect(dialog).toMatch(/^<dialog id="away" aria-labelledby="away-name">/);
  expect(dialog).toContain('<p id="away-p" aria-live="polite">');
  expect(core).toMatch(/addEventListener\('pagehide', \(\)=>\{\s*if\(!coverNow\(\)\) return;\s*raise\(\);/);
  // (b)
  expect(away).toContain("wroteAtLeave = sayLeft();");
  expect(away).toContain("if (!wroteAtLeave) sayAgain();");
  // (c)
  expect(away).toContain("if (!left && document.activeElement?.closest(SHOWN_OVER)) return;");
  expect(away).toContain("if (!cover || questionShows()) return;");
  // (d)
  expect(away).toContain("if (document.activeElement !== line) focusBack(focusBefore, { byPointer: true });");
  expect(read("frontend", "src", "hooks.js")).toContain('const target = view?.querySelector("h1, h2") || view;');
  // (e)
  expect(away).toContain('id: "away-title", tabindex: "-1", text: COVER_TITLE });');
  expect(away).toMatch(/text: TRY_AGAIN \}\);\n\s+button\.hidden = true;/);
  expect(away).toContain("cover.button.hidden = !offer;");
  expect(SHEET.console()).toMatch(/^\[hidden\] \{ display: none !important; \}$/m);
  // (f)
  expect(away).toMatch(/\(left \? cover\?\.heading : document\.querySelector\(`\$\{SHOWN_OVER\} input`\)/);
  expect(away).toMatch(/\|\| cover\?\.heading\)\?\.focus\(\);\n\s+\/\/ B8b-LN2-2: the cover's sentence heard once/);
  expect(core).toMatch(/awayWords\(AWAY_ASKING, false\);\s*raise\(\);\s*askNow\(\);/);
});

// Chat 60 (C26 and C27; the manager's N2704 and N2707 - the form review's Q60-1, the re-check's V60-4): the statement
// says the day it was last brought up to date, and that day is never earlier than the last day in the name of the
// paragraph of the look its count names, than the day 2.3's reviews run to, or than any day that 2.2 and 2.3 write as
// one or two digits and a month's full name (the third reads no day written otherwise, such as "13 Dec", and none
// outside 2.2 and 2.3). A day keeps the year written right after it; one with none is of the audit's year, or of the
// next when its month comes before the audit's - so "5 January", after an audit of 28 November 2026, is of 2027, and a
// day with no year is read rightly from the audit's month to the month before it a year on. So a look or a review
// written into 2.2 or 2.3 with a later day so written - with its year, or without one in that span -, the date not
// moved, fails here. The words and the rule are two tests, so that a mutant of the date is seen by the rule itself,
// not only by the words. Section 3's paragraph on Phase 9c's screens carries a day of its own, and the rule reads it
// too (chat 72, the final review's s5-scores-6: the paragraph came on 22 December, the date stayed at the 12th)
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];
function dayOf(date, month, year) {
  expect(MONTHS, month).toContain(month);
  return Date.UTC(Number(year), MONTHS.indexOf(month), Number(date));
}
test("its date: written on 5 December 2026, last brought up to date on 23 December 2026", () => {
  expect(statement().replace(/\s+/g, " ")).toContain("Written on 5 December 2026, and last brought up to date on "
    + "23 December 2026, from the project's own record of its tests, its reviews and its looks in a browser.*");
});
test("its date is never earlier than its last look, the day its reviews run to, any day 2.2 and 2.3 name, or the newest screens'", () => {
  const text = statement().replace(/\s+/g, " ");
  const dated = /and last brought up to date on (\d{1,2}) (\w+) (\d{4}), from the project's own record/.exec(text);
  expect(dated, "the day it was last brought up to date").not.toBeNull();
  const updated = dayOf(dated[1], dated[2], dated[3]);
  // the audit's month and year - a day written with no year takes its year from them - and the count of looks
  const looks = /\(\d{1,2} (\w+) (\d{4})\), and (\w+) looks followed the rounds of work/.exec(text);
  expect(looks, "the audit's day and the count of looks").not.toBeNull();
  expect(MONTHS, "the audit's month").toContain(looks[1]);
  const yearOf = (month) => Number(looks[2]) + (MONTHS.indexOf(month) < MONTHS.indexOf(looks[1]) ? 1 : 0);
  // the last look it counts: the one its count names (as "its looks" reads it), by the last day of its paragraph's name
  const named = `The ${ORDINALS[NUMBERS[looks[3]] - 1]} look \\((?:\\d{1,2}-)?(\\d{1,2}) (\\w+)\\)`;
  const last = new RegExp(named).exec(text);
  expect(last, "the last look's paragraph").not.toBeNull();
  expect(updated, last[0]).toBeGreaterThanOrEqual(dayOf(last[1], last[2], yearOf(last[2])));
  // the day 2.3's reviews run to
  const reviews = /Reviewers read the code of both apps [^.]*\.2 after [^.]* to (\d{1,2}) (\w+) (\d{4})\./.exec(text);
  expect(reviews, "the day 2.3's reviews run to").not.toBeNull();
  expect(updated, reviews[0]).toBeGreaterThanOrEqual(dayOf(reviews[1], reviews[2], reviews[3]));
  // every day 2.2 and 2.3 write with a month's full name, also in a sentence of its own (V60-4)
  const told = text.slice(text.indexOf("### 2.2 In a real browser"), text.indexOf("## 3. What was not tested"));
  const days = [...told.matchAll(new RegExp(`\\b(\\d{1,2}) (${MONTHS.join("|")})(?: (\\d{4}))?\\b`, "g"))];
  expect(days.length, "the days 2.2 and 2.3 name").toBeGreaterThan(10);
  for (const [day, date, month, year] of days) {
    expect(updated, day).toBeGreaterThanOrEqual(dayOf(date, month, year ?? yearOf(month)));
  }
  // the day section 3 gives the newest screens (Phase 9c's)
  const screens = /- The newest screens, as they stand on (\d{1,2}) (\w+) (\d{4})\./.exec(text);
  expect(screens, "the day the newest screens stand for").not.toBeNull();
  expect(updated, screens[0]).toBeGreaterThanOrEqual(dayOf(screens[1], screens[2], screens[3]));
});

// Phase 9c, Doc5 (the user's A1 of 19 December: "All of it to Phase 10"): what 9c drew is not checked, and the
// statement says so where it lists what was not tested - and beside "every view and dialog", which was written before
// it. Each screen it names is in the code under that name; the day a test of the two axe suites opens one of the three
// pages, or draws the drawer's new part, this fails until the statement follows
test("the screens of Phase 9c are named as not checked - and no axe test opens one of them", () => {
  const text = statement().replace(/\s+/g, " ");
  const missing = text.slice(text.indexOf("## 3. What was not tested"), text.indexOf("## 4. Known limits"));
  const said = missing.slice(missing.indexOf("- The newest screens"), missing.indexOf("- What changed on the other screens"));
  expect(missing).toContain("- The newest screens, as they stand on 23 December 2026. These are not checked for accessibility at "
    + "all, neither by a test nor by a look:");
  const pages = read("frontend", "src", "App.jsx");
  const drawn = (name) => read("frontend", "src", "components", ...name.split("/"));
  for (const name of ["AI provider", "Simulations", "How this score is calculated"]) {
    expect(pages, name).toContain(`name: "${name}"`);
    expect(said, name).toContain(name);
  }
  for (const [part, file, heading] of [["demo inbox", "simulations/DemoInbox.jsx", "Demo inbox"],
    ["live trace", "simulations/LiveTrace.jsx", "Live trace"],
    ["calculation", "simulations/RunCalculation.jsx", "The calculation"]]) {
    expect(drawn(file), file).toContain(`<h2>${heading}</h2>`);
    expect(said, part).toContain(part);
  }
  expect(drawn("ScoreExplanation.jsx")).toContain(">How this score adds up</h3>");
  expect(said).toContain('"How this score adds up"');
  for (const page of ["sim_landing.html", "sim_teaching.html"]) {
    expect(existsSync(join(repo, "backend", "app", "static", page)), page).toBe(true);
  }
  expect(said).toContain("a local run's landing page and its teaching page");
  expect(said).toContain("Checking them is planned for after the submission of 31 December 2026.");
  expect(text).toContain("In the console, every view and dialog in both palettes, except the screens that section 3 names:");
  // ... and who made the looks and the reviews (Phase 11a)
  expect(text).toContain("In the audit and the looks our AI coding tool drove the browser; no user of assistive technology took "
    + "part.");
  expect(text).toContain("They were AI agents that had not written the code.");
  for (const suite of ["AxeEveryScreen.test.jsx", "AxeFilled.test.jsx"]) {
    const axeSuite = read("frontend", "src", suite);
    expect(axeSuite, suite).not.toMatch(/#\/(simulations|calculation|aiprovider)/);
    expect(axeSuite, suite).toContain("`Couldn't load how this score adds up: ${NOT_EXPLAINED}`");
  }
});

// Chat 76, G27: the statement said both palettes of every screen. The signed-out screens after the sign-in card are
// drawn in one, and no axe test of either app draws the cover - the day one does, this fails until the statement follows
test("which screens axe checks in one palette alone, and that no axe test draws the cover", () => {
  const text = statement().replace(/\s+/g, " ");
  const filled = read("frontend", "src", "AxeFilled.test.jsx");
  expect(text).toContain("In the console, the other signed-out screens, in the dark palette only: the code step, setting up "
    + "two-step sign-in, Forgot password, the first set-up, an account link's page, a sign-in the server ended, a server that "
    + "could not be asked, and an account with no department yet (`frontend/src/AxeFilled.test.jsx`,");
  expect(filled).not.toMatch(/palette|THEME_KEY|dataset\.theme|phish_console_theme/i);
  expect(filled.slice(filled.indexOf('describe("axe on the signed-out screens"')).match(/\n {2}test\(/g)).toHaveLength(8);
  expect(read("frontend", "src", "theme.js")).toContain('(systemQuery()?.matches ? "light" : "dark")');
  expect(text).toContain("In the portal, every screen of its page in both palettes, except the cover that section 3 names:");
  expect(text).toContain("- The cover over a page that comes back, with axe-core, in both apps. No axe test draws it.");
  for (const suite of [["frontend", "src", "AxeFilled.test.jsx"], ["frontend", "src", "AxeEveryScreen.test.jsx"],
    ["portal", "spa-tests", "accessible-screens.test.js"]]) {
    expect(read(...suite), suite.join("/")).not.toMatch(/\baway\b|pagehide|pageshow|Checking your sign-in/i);
  }
});

test("both guides and the README's list of documents lead to it", () => {
  const link = "`docs/ACCESSIBILITY.md`";
  expect(read("docs", "Administration.md")).toContain(link);
  expect(read("docs", "PORTAL_GUIDE.md")).toContain(link);
  expect(read("README.md")).toMatch(/\n\| \[`docs\/ACCESSIBILITY\.md`\]\(docs\/ACCESSIBILITY\.md\) \| [^|\n]+ \|\n/);
});
