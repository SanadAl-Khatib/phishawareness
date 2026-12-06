// G1 (the manager's F58-2): only a reload ends a cover of a page that is never shown again - so the module's "page
// loaded afresh" exists for the tests' setup alone, never for the console (as api.js pageOpenedSignedOut, leftTab.test.js)
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

test("only the tests' setup loads the page afresh", () => {
  const src = join(process.cwd(), "src");
  const callers = readdirSync(src, { recursive: true }).map(String)
    .filter((f) => /\.(js|jsx)$/.test(f) && !/\.test\./.test(f))
    .filter((f) => readFileSync(join(src, f), "utf-8").includes("pageLoadedAfresh"))
    .map((f) => f.replace(/\\/g, "/"));
  expect(callers.sort()).toEqual(["away.js", "test/setup.js"]);
});
