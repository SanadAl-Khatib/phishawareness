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

// every rule whose selector list names `selector` (review FX12)
const rulesFor = (selector) => [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)]
  .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");

test.each([".modal h2", ".modal p", ".login-sub"])("%s breaks a long email address anywhere (1.4.10, review FX12)",
  (selector) => {
    expect(rulesFor(selector)).toMatch(/overflow-wrap:\s*anywhere/);
  });

test("the Security page's rows wrap at 320 px, and a long browser or network breaks anywhere (Phase 7a)", () => {
  expect(rulesFor(".sec-item")).toMatch(/flex-wrap:\s*wrap/);
  expect(rulesFor(".sec-what")).toMatch(/overflow-wrap:\s*anywhere/);
  expect(rulesFor(".sec-what")).toMatch(/min-width:\s*0/);
});

test("a form's or a dialog's buttons wrap at 320 px (Phase 7a)", () => {
  expect(rulesFor(".form-actions")).toMatch(/flex-wrap:\s*wrap/);
});

test("the console's tabs wrap at 320 px - an administrator has five or six (Phase 7a, \"To review\")", () => {
  expect(rulesFor(".tabs")).toMatch(/flex-wrap:\s*wrap/);
});

test("a disabled button looks disabled - the danger button too (review FX12)", () => {
  expect(rulesFor(".btn:disabled")).toMatch(/opacity:\s*0?\.6/);
  expect(rulesFor(".btn:disabled")).toMatch(/cursor:\s*not-allowed/);
});
