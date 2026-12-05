// Phase 8, the documents' follow-up (DOC2's part A, item 3 - S11's N1816 with N2014): the administrators' guide says
// what a roster import does with a file that holds a NUL character (0x00) - it is refused whole, before anything is
// imported, its row named; row 1 (the column names: a file saved as UTF-16) asks for the file as CSV UTF-8. Held here
// to the import's code (backend/app/api/manage/roster.py). The guide and the code are read as files.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");

test("the guide's roster import refuses a file with a NUL as the import does", () => {
  const code = read("backend", "app", "api", "manage", "roster.py");
  // the whole file is read for its first NUL before anything is applied, and refused with its row
  expect(code).toMatch(/row = _first_nul\(csv\.DictReader\(io\.StringIO\(raw\)\)\)\s*\n\s*if row is not None:\s*\n\s*raise HTTPException\(422, NUL_IN_HEADER if row == 1 else NUL_IN_ROW\.format\(row=row\)\)\s*\n\s*lock_roster\(/);
  expect(code).toMatch(/NUL_IN_ROW = \("Row \{row\} of the file holds a NUL character \(0x00\), which cannot be imported - nothing was "/);
  expect(code).toMatch(/a file saved as UTF-16 "\s*\n\s*"has one after every letter\. Save the file as CSV UTF-8/);
  const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
  expect(guide).toContain("A file that holds a NUL character (0x00) - invisible on screen; a file saved as UTF-16 has "
    + "one after every letter - is refused whole, before anything is imported, and the refusal names its row: for row "
    + "1, the column names, it asks for the file to be saved as CSV UTF-8.");
});
