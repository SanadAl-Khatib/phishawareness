// The documents' tests (Phase 9c, Doc-a): a file of the repository read as text, and one value taken from the code - so
// that a document's names and numbers are held to the code that sets them, never typed twice. Python is read as text
// (the SpecPackaging.test.js pattern); a pattern that finds nothing fails, named, instead of passing on nothing.
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
export const read = (path) => readFileSync(join(repo, ...path.split("/")), "utf-8");
export const isThere = (path) => existsSync(join(repo, ...path.split("/")));
// a text with its lines joined: how a document is wrapped is not what is held
export const flat = (text) => text.replace(/\s+/g, " ");
// the first group a pattern finds in a file of the repository
export const one = (path, pattern) => {
  const found = read(path).match(pattern);
  expect(found, `${path}: ${pattern}`).not.toBeNull();
  return found[1];
};
// a Python constant that is a whole number: `NAME = 10`
export const number = (path, name) => Number(one(path, new RegExp(`^ *${name} = ([\\d_]+)`, "m")).replaceAll("_", ""));
// the quoted words of a Python tuple, list or set: `NAME = ("a", "b")`
export const words = (path, name) => [...one(path, new RegExp(`^${name} = [({[]([^)}\\]]*)[)}\\]]`, "m"))
  .matchAll(/"([^"]*)"/g)].map((found) => found[1]);
// a part of a document, from its heading to the next one of the same level or higher
export const part = (path, heading) => {
  const text = read(path);
  const at = text.indexOf(`\n${heading}`);
  expect(at, `${path}: ${heading}`).toBeGreaterThan(-1);
  const level = heading.match(/^#+/)[0].length;
  const rest = text.slice(at + 1 + heading.length);
  const next = rest.search(new RegExp(`\\n#{1,${level}} `));
  return flat(heading + (next < 0 ? rest : rest.slice(0, next)));
};
