// Phase 8, item 12b: since the split (item 12) the page is index.html and the scripts it loads - app.js is only the
// transition file for a page cached from before Phase 8 (item 1b). The CI step and the page tests' own notes say so.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

const ROOT = join(process.cwd(), "..");
const read = (...parts) => readFileSync(join(ROOT, ...parts), "utf-8");

test("the CI step that runs the page tests names the page's scripts, not app.js", () => {
  const step = read(".github", "workflows", "ci.yml").split("\n").find((l) => l.includes("Portal page tests"));
  expect(step).toBe("      - name: Portal page tests (Vitest, jsdom - the portal page's scripts)");
});

test("the page tests' runner says what they load: index.html and the scripts it names", () => {
  const notes = read("frontend", "vitest.portal.config.js").split("\n").slice(0, 4).join("\n");
  expect(notes).not.toContain("app.js");
  expect(notes).toContain("portal/app/static/index.html and the scripts it loads");
});
