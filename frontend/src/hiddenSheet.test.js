// Phase 8, the re-look's B8b-LN2-4 (chat 59's fourth fix round): an element with the `hidden` attribute is never
// shown. The browser's own `[hidden] { display: none }` is beaten by ANY rule of the console's sheet that sets
// `display` - `.primary-btn`'s inline-flex showed the CHECKING cover's "Try again" while it was hidden (the NVDA
// experiment: 8 of 8 first Tabs under that cover reached it). jsdom has no cascade - every test saw it hidden - so this
// reads the sheet, as awaySheet.test.js does: one rule of its own, at the sheet's top level, that no class can beat.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const raw = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");
const sheet = raw.replace(/\/\*[\s\S]*?\*\//g, "");

test("B8b-LN2-4: [hidden] is display: none !important - a rule of its own, at the sheet's top level", () => {
  expect(sheet).toMatch(/(^|\n)\[hidden\] \{ display: none !important; \}\n/);
  expect(sheet.match(/\[hidden\]\s*\{/g)).toHaveLength(1);
  // at the top level: no @media or other block is open where it stands
  const before = sheet.slice(0, sheet.indexOf("[hidden] {"));
  expect(before.split("{").length).toBe(before.split("}").length);
});

test("B8b-LN2-4: no rule of the sheet can beat it - nothing sets display !important but to none", () => {
  const important = [...sheet.matchAll(/display:\s*([^;}]*?)\s*!important/g)].map((m) => m[1]);
  expect(important.length).toBeGreaterThan(0);
  for (const value of important) expect(value).toBe("none");
});

test("B8b-LN2-4: what it was for - the cover's \"Try again\" is a .primary-btn, whose own rule sets display", () => {
  const at = sheet.indexOf(".primary-btn {");
  expect(at).toBeGreaterThanOrEqual(0);
  expect(sheet.slice(at, sheet.indexOf("}", at))).toMatch(/display:\s*inline-flex/);
  const away = readFileSync(join(process.cwd(), "src", "away.js"), "utf-8");
  expect(away).toMatch(/el\("button", \{ type: "button", class: "primary-btn", text: TRY_AGAIN \}\);\n\s+button\.hidden = true;/);
});
