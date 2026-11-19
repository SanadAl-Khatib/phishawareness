// The console's country names are the backend's (Phase 7b, N195): the table in
// countryNames.js is written from backend/app/countries/names.py - a change
// there that this table does not have would make the two say a country
// differently.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { NAMES } from "./countryNames.js";

test("every code and name is the backend's, and no other", () => {
  // the tests run from frontend/ (npm test, the baseline)
  const source = readFileSync(join(process.cwd(), "..", "backend", "app", "countries", "names.py"), "utf8");
  const table = source.slice(source.indexOf("NAMES"), source.indexOf("}", source.indexOf("NAMES")));
  const backend = Object.fromEntries([...table.matchAll(/"([A-Z]{2})": "([^"]+)"/g)].map((m) => [m[1], m[2]]));
  expect(Object.keys(backend)).toHaveLength(249);
  expect(NAMES).toEqual(backend);
});
