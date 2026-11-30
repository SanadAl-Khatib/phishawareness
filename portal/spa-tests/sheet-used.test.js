// Phase 8, the tidy step (the code review's RC7): the style sheet holds nothing the page never uses. A colour token no
// rule reads (`--critical` - its readable form is `--critical-text`, the band's wash and line its own tokens) and a
// class no element of the page carries (`.mono`) only mislead the next reader. Every token the palettes define is read
// by a rule (or by the page's code), and every class a rule names is one the page draws (its markup, its scripts).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { CSS, HEAD_SCRIPTS, SOURCE } from "./harness.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const PAGE = INDEX + SOURCE + HEAD_SCRIPTS.map((f) => readFileSync(join(STATIC, f), "utf-8")).join("");
const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");

test("every token the palettes define is read somewhere", () => {
  const defined = [...new Set([...plain.matchAll(/(--[\w-]+)\s*:/g)].map((m) => m[1]))];
  expect(defined.length).toBeGreaterThan(20);
  const unread = defined.filter((t) => !plain.includes(`var(${t})`) && !PAGE.includes(`var(${t})`));
  expect(unread).toEqual([]);
});

test("every class a rule names is one the page draws", () => {
  const rules = plain.replace(/@font-face\{[^}]*\}/g, "").replace(/@[\w-]+[^{]*\{/g, "");
  const selectors = [...rules.matchAll(/([^{}]+)\{[^{}]*\}/g)].map((m) => m[1]);
  const classes = [...new Set(selectors.flatMap((s) => [...s.matchAll(/\.([A-Za-z][\w-]*)/g)].map((m) => m[1])))];
  expect(classes.length).toBeGreaterThan(50);
  // drawn: in a class attribute, or named in the page's code as a word of a class list (a string)
  const drawn = (c) => new RegExp(`class="[^"]*\\b${c}\\b|['"\`][^'"\`]*\\b${c}\\b[^'"\`]*['"\`]`).test(PAGE);
  expect(classes.filter((c) => !drawn(c))).toEqual([]);
});
