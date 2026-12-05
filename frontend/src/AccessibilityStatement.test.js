// Phase 8, the portal plan's item 19 for both apps (N1802): `docs/ACCESSIBILITY.md` is the accessibility statement of
// the console and the portal - its aim, how they were tested, what was not, the known limits, how to tell the project
// of a problem. Held here: its parts are there; every file of the repository it names as evidence exists (a test file
// renamed or gone fails here, not in a reader's hands); both guides and the README's list of documents lead to it.
// The documents are read as files.
import { existsSync, readFileSync } from "node:fs";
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

test("both guides and the README's list of documents lead to it", () => {
  const link = "`docs/ACCESSIBILITY.md`";
  expect(read("docs", "Administration.md")).toContain(link);
  expect(read("docs", "PORTAL_GUIDE.md")).toContain(link);
  expect(read("README.md")).toMatch(/\n\| `docs\/ACCESSIBILITY\.md` \| [^|\n]+ \|\n/);
});
