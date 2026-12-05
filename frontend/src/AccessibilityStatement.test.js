// Phase 8, the portal plan's item 19 for both apps (N1802): `docs/ACCESSIBILITY.md` is the accessibility statement of
// the console and the portal - its aim, how they were tested, what was not, the known limits, how to tell the project
// of a problem. Held here: its parts are there; every file of the repository it names as evidence exists (a test file
// renamed or gone fails here, not in a reader's hands); both guides and the README's list of documents lead to it.
// The documents are read as files.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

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
const sources = (dir, pattern) => readdirSync(join(repo, dir), { recursive: true }).map(String)
  .filter((file) => pattern.test(file) && !/\.test\.|(^|[\\/])test[\\/]/.test(file))
  .map((file) => readFileSync(join(repo, dir, file), "utf-8")).join("\n");
const CODE = {
  console: () => sources("frontend/src", /\.(js|jsx)$/) + read("frontend", "index.html") + read("frontend", "public",
    "theme-boot.js"),
  portal: () => sources("portal/app/static", /\.(js|html)$/),
};
const SHEETS = () => read("frontend", "src", "styles.css") + read("portal", "app", "static", "css", "portal.css");
// [the words in the section, the pattern in the code, whose code]
const RELIES_ON = [
  ["the `inert` attribute", /\binert\b/, ["console", "portal"]],
  ["`matchMedia`", /\bmatchMedia\(/, ["console", "portal"]],
  ["`prefers-color-scheme`", /prefers-color-scheme/, ["console", "portal"]],
  ["Unicode property escapes (`\\p{Nd}`", /\\p\{Nd\}/, ["console", "portal"]],
  ["`Intl.ListFormat`", /new Intl\.ListFormat\(/, ["console"]],
  ["`timeStyle` and `hourCycle`", /timeStyle: "short", hourCycle: "h23"/, ["console"]],
  ["`AbortController`", /new AbortController\(\)/, ["console"]],
  ["JavaScript modules", /<script type="module"/, ["console"]],
  ["`showModal()`", /\.showModal\(\)/, ["portal"]],
  ["`crypto.getRandomValues`", /crypto\.getRandomValues\(/, ["portal"]],
  ["`TextEncoder`", /new TextEncoder\(\)/, ["portal"]],
  ["`replaceChildren`", /\.replaceChildren\(/, ["portal"]],
  ["`toggleAttribute`", /\.toggleAttribute\(/, ["portal"]],
  ["`localStorage`", /localStorage\.(get|set)Item\(/, ["console", "portal"]],
  ["`sessionStorage`", /sessionStorage\.(get|set)Item\(/, ["portal"]],
  ["`navigator.clipboard`", /navigator\.clipboard\.writeText\(/, ["console", "portal"]],
  ["`ResizeObserver`", /typeof ResizeObserver === "undefined" \? null : new ResizeObserver\(/, ["console"]],
];
const IN_SHEETS = [["`:focus-visible`", /:focus-visible/], ["`prefers-reduced-motion`", /prefers-reduced-motion/],
  ["`forced-colors`", /forced-colors/], ["`position: sticky`", /position:\s*sticky/], ["`min()`", /\bmin\(/],
  ["`inset`", /\binset:/], ["`scroll-margin`", /scroll-margin/]];

test("its browsers: each feature it says the code relies on is used there, each it calls not needed is not", () => {
  const text = statement().replace(/\s+/g, " ");
  expect(statement()).toContain("\n## 6. Supported browsers\n");
  const section = text.slice(text.indexOf("## 6. Supported browsers"));
  const code = { console: CODE.console(), portal: CODE.portal() };
  for (const [words, pattern, apps] of RELIES_ON) {
    expect(section, words).toContain(words);
    for (const app of apps) expect(code[app], `${words} in the ${app}`).toMatch(pattern);
  }
  for (const [words, pattern] of IN_SHEETS) {
    expect(section, words).toContain(words);
    expect(SHEETS(), words).toMatch(pattern);
  }
  // not needed - and not used
  expect(section).toContain("`crypto.subtle` (the portal works out the SHA-256 it needs itself");
  expect(code.portal + code.console).not.toMatch(/crypto\.subtle\./);
  expect(section).toContain("a service worker (neither app has one)");
  expect(code.portal + code.console).not.toMatch(/serviceWorker/);
  expect(section).toContain("`:has()` (neither style sheet uses it)");
  expect(SHEETS()).not.toContain(":has(");
});

test("both guides and the README's list of documents lead to it", () => {
  const link = "`docs/ACCESSIBILITY.md`";
  expect(read("docs", "Administration.md")).toContain(link);
  expect(read("docs", "PORTAL_GUIDE.md")).toContain(link);
  expect(read("README.md")).toMatch(/\n\| `docs\/ACCESSIBILITY\.md` \| [^|\n]+ \|\n/);
});
