// Reflow (WCAG 1.4.10, review FX14): at 400 % zoom or in a short window the
// "Still there?" dialog must scroll - a backdrop that only centres it cuts off
// its top and bottom (the Stay button may be out of reach). Read from
// styles.css itself, as contrast.test.js does.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
const rule = (selector) => {
  const m = css.match(new RegExp(`(^|\\n)${selector.replace(/[.*]/g, "\\$&")}\\s*\\{([^}]*)\\}`));
  if (!m) throw new Error(`no rule ${selector}`);
  return m[2];
};

test("the dialog's backdrop scrolls, and centring never cuts off the dialog's top", () => {
  expect(rule(".modal-scrim")).toMatch(/overflow-y:\s*auto/);
  expect(rule(".modal-scrim")).not.toMatch(/place-items:\s*center/);
  expect(rule(".modal")).toMatch(/margin:\s*auto/);
});
