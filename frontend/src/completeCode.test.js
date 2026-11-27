// The code to go on sends only a COMPLETE code (the user's Gate 2 answer A1; N643, N652): what the servers' own
// check (totp.normalise, both apps) reads as the authenticator's code - at most 64 characters that, with every
// white-space character dropped, are six decimal digits of any script. White space is exactly what Python's
// str.split() drops: 29 code points. The digits are the browser's own list (\p{Nd}).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";
import { isCompleteCode } from "./twoStep.js";

const SPACES = [0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x85, 0xa0, 0x1680,
                0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a,
                0x2028, 0x2029, 0x202f, 0x205f, 0x3000];
// white space to JavaScript's trim() (U+FEFF), zero-width (U+200B), white space in an older Unicode (U+180E) -
// none of them is white space to the servers
const NOT_SPACES = [0xfeff, 0x200b, 0x180e];
const hex = (cp) => `U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
const between = (cp) => `123${String.fromCodePoint(cp)}456`;
const six = (first) => Array.from({ length: 6 }, (_, i) => String.fromCodePoint(first + i)).join("");

describe("a complete code (A1, N652)", () => {
  test.each(SPACES.map((cp) => [hex(cp), cp]))("%s between the digits is white space: complete", (_, cp) => {
    expect(isCompleteCode(between(cp))).toBe(true);
  });

  test.each(NOT_SPACES.map((cp) => [hex(cp), cp]))("%s between the digits is no white space: not complete",
    (_, cp) => {
      expect(isCompleteCode(between(cp))).toBe(false);
    });

  test("of every code point, exactly those 29 are dropped between the digits", () => {
    const dropped = [];
    for (let cp = 0; cp <= 0x10ffff; cp += 1) {
      if (cp >= 0xd800 && cp <= 0xdfff) continue;          // a surrogate is no character alone
      if (isCompleteCode(between(cp))) dropped.push(hex(cp));
    }
    expect(dropped).toEqual(SPACES.map(hex));
  });

  test("six decimal digits of any script: Arabic-Indic, Devanagari, fullwidth - and white space around them", () => {
    expect(isCompleteCode(six(0x660))).toBe(true);
    expect(isCompleteCode(six(0x966))).toBe(true);
    expect(isCompleteCode(six(0xff10))).toBe(true);
    expect(isCompleteCode(" 123 456 ")).toBe(true);
    expect(isCompleteCode(`\t${six(0x660)}${String.fromCodePoint(0x3000)}`)).toBe(true);
  });

  test("five or seven digits, a letter, a dash or a point, nothing at all: not complete", () => {
    for (const typed of ["12345", "1234567", "12345a", "abcdef", "123-456", "123.456", "", "      "]) {
      expect(isCompleteCode(typed), JSON.stringify(typed)).toBe(false);
    }
    expect(isCompleteCode(six(0x660).slice(0, 5))).toBe(false);
  });

  test("at most 64 characters: six digits and 58 spaces are complete, six digits and 59 are not", () => {
    expect(isCompleteCode(`123456${" ".repeat(58)}`)).toBe(true);
    expect(isCompleteCode(`123456${" ".repeat(59)}`)).toBe(false);
  });
});

// The class is written in escapes only (N652): a typed invisible character can turn into the character itself,
// and a literal U+2028 or U+2029 inside a regex literal is a syntax error.
test("the line that holds the white space is printable ASCII only - the class in escapes", () => {
  const src = readFileSync(join(process.cwd(), "src", "twoStep.js"), "utf-8");   // run from frontend/
  const lines = src.split("\n").filter((line) => line.includes("const CODE_SPACE ="));
  expect(lines).toHaveLength(1);
  expect([...lines[0]].filter((ch) => ch < " " || ch > "~").map((ch) => hex(ch.codePointAt(0)))).toEqual([]);
});
