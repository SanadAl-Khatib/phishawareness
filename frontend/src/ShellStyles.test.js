// Phase 8, S7: what the shell's stylesheet must keep - read from styles.css itself, as reflow.test.js does.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");   // run from frontend/
// every rule whose selector list names `selector`
const rulesFor = (selector) => [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)]
  .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");

test("a long email address in the account group wraps - never cut off (WCAG 1.4.10, FX12)", () => {
  expect(rulesFor(".who .email")).toMatch(/overflow-wrap:\s*anywhere/);
  expect(css).not.toMatch(/text-overflow:\s*ellipsis/);
});

test("the line under the view's name wraps too", () => {
  expect(rulesFor(".page-sub")).toMatch(/overflow-wrap:\s*anywhere/);
});

test("a heading the page focuses keeps its ring; only other script-focused boxes lose it (N706)", () => {
  expect(css).not.toMatch(/(^|\n)\[tabindex="-1"\]:focus\s*\{[^}]*outline:\s*none/);
  expect(css).toMatch(/\[tabindex="-1"\]:focus:not\(h1, h2, h3\)\s*\{[^}]*outline:\s*none/);
});

test("the skip link is out of sight until it has the focus, then in sight", () => {
  expect(rulesFor(".skip-link")).toMatch(/top:\s*-\d+px/);
  expect(rulesFor(".skip-link:focus")).toMatch(/top:\s*\d+px/);
});
