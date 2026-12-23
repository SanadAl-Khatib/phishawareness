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
  expect(code).toMatch(/row = _first_nul\(raw, filled\)\s*\n\s*if row is not None:\s*\n\s*raise HTTPException\(422, NUL_IN_HEADER if row == 1 else NUL_IN_ROW\.format\(row=row\)\)\s*\n[\s\S]*?\n {4}lock_roster\(/);
  expect(code).toMatch(/NUL_IN_ROW = \("Row \{row\} of the file holds a NUL character \(0x00\), which cannot be imported - nothing was "/);
  expect(code).toMatch(/a file saved as UTF-16 "\s*\n\s*"has one after every letter\. Save the file as CSV UTF-8/);
  const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
  expect(guide).toContain("Two more things refuse the whole file, and the refusal names the row: - A NUL character (0x00). It "
    + "cannot be seen on screen; a file saved as UTF-16 has one after every letter. When row 1, the column names, holds "
    + "one, the refusal asks for the file to be saved as CSV UTF-8.");
});

test("the guide's file that cannot be read as CSV is refused by both imports, as the one reader they share says it", () => {
  const uploads = read("backend", "app", "api", "uploads.py");
  expect(uploads).toContain('"Row {row} of the file cannot be read as CSV, so nothing was imported: a cell in it is longer "');
  expect(uploads).toMatch(/except csv\.Error:\s*\n\s*raise HTTPException\(400, UNREADABLE\.format\(row=number\)\)/);
  expect(read("backend", "app", "api", "routes.py")).toContain("for row in csv_rows(raw, _EVENT_COLUMNS):");
  expect(read("backend", "app", "api", "manage", "roster.py")).toContain("in enumerate(csv_rows(raw, _ROSTER_COLUMNS), start=2):");
  const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
  expect(guide).toContain("A row that cannot be read as CSV: a cell of more than 131,072 characters, often a quotation mark "
    + "that is never closed, or a line that ends in a carriage return without a line feed. The events' import (`/events/csv`) "
    + "refuses such a file too.");
  const security = read("SECURITY.md").replace(/\s+/g, " ");
  expect(security).toContain("The two CSV imports read a file a row at a time, each row only as wide as it is, so a small file");
});

// the final security review, be-data-5: the roster file's limits, as the import holds them
test("the guides' limits of a roster file are the import's", () => {
  const code = read("backend", "app", "api", "manage", "roster.py");
  const [rows, refused, named] = ["MAX_ROWS", "MAX_REFUSED", "ERRORS_SAID"]
    .map((name) => Number(code.match(new RegExp(`\\n${name} = ([\\d_]+)\\n`))[1].replaceAll("_", "")).toLocaleString("en-US"));
  const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
  expect(guide).toContain(`hold at most ${rows} rows. Rows that cannot be imported are left out: the message names the first three `
    + `and how many more there are, and the line under it opens to the first ${named}. When there are more than ${refused} of `
    + "them, the whole file is refused.");
  // the message has three of the answer's; the list under it all of them (ManageRosterImport.test.jsx)
  expect(read("frontend", "src", "components", "ManageRoster.jsx")).toContain("const SAID_AT_ONCE = 3;");
  expect(read("SECURITY.md").replace(/\s+/g, " ")).toContain(`from a file of at most ${rows} rows, and checks every row before it `
    + "takes the organisation's lock.");
});
