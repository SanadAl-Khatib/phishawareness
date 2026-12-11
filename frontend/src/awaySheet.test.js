// Phase 8, G1a (the security review's change 1): the cover's rule reaches EVERY element of the page - an inherited
// `visibility: hidden` is beaten by a rule that sets `visible` itself, as the phone drawer's does (`.sidebar.open`),
// so each element is hidden `!important`; only the cover and the code question, with what is inside them, are shown
// `!important`. The cover sits above the phone drawer and below the code question's dialog.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const sheet = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");
const rule = (selector) => {
  const at = sheet.indexOf(`${selector} {`) >= 0 ? sheet.indexOf(`${selector} {`) : sheet.indexOf(`${selector}{`);
  expect(at, selector).toBeGreaterThanOrEqual(0);
  return sheet.slice(sheet.indexOf("{", at) + 1, sheet.indexOf("}", at));
};
const zOf = (selector) => Number(/z-index:\s*(\d+)/.exec(rule(selector))[1]);

// the selectors of every rule that shows `!important`
const shownBy = () => [...sheet.matchAll(/([^{}]+)\{[^}]*visibility:\s*visible\s*!important[^}]*\}/g)]
  .flatMap((m) => m[1].split(",").map((s) => s.trim()));

test("covered: every element of the page hidden !important, the cover and the code question shown !important", () => {
  expect(rule("html[data-away] body *")).toMatch(/visibility:\s*hidden\s*!important/);
  const selectors = shownBy();
  for (const s of ["html[data-away] .away-cover", "html[data-away] .away-cover *",
                   'html[data-away]:not([data-away="left"]) .over-cover',
                   'html[data-away]:not([data-away="left"]) .over-cover *']) expect(selectors, s).toContain(s);
  expect(rule(".sidebar.open")).toMatch(/visibility:\s*visible/);   // the drawer's own rule, beaten by !important
});

// F58r-2: a page left for good (`data-away="left"`) shows "This page was left" and "Start again" alone - the code
// question is shown above the CHECKING cover only (its right code could uncover nothing there)
test("the code question is shown above the checking cover only - never above a page left for good", () => {
  const selectors = shownBy();
  expect(selectors.filter((s) => s.includes(".over-cover") && !s.includes(':not([data-away="left"])'))).toEqual([]);
});

test("the cover: above the phone drawer, below the code question's dialog; drawn only while not hidden", () => {
  expect(zOf(".away-cover:not([hidden])")).toBeGreaterThan(zOf("  .sidebar"));
  expect(zOf(".away-cover:not([hidden])")).toBeLessThan(zOf(".modal-scrim"));
  expect(rule(".away-cover:not([hidden])")).toMatch(/position:\s*fixed/);
  expect(rule(".away-cover:not([hidden])")).toMatch(/inset:\s*0/);
});
