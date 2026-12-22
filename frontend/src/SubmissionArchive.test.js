// Phase 9c, H-c (the user's decision of 22 December 2026: "Leave it out"): the presenter's own page for the judges' day,
// and its two tests, stay in the project and out of the submission archive. make-submission.ps1 has the one list of them;
// what is held here is that the list is true of the project, that the script leaves out what it lists and says so, and
// that no file IN the archive sends its reader to one that is not. This test ships: in the submitted copy, which is no git
// repository and has none of the files, the two tests of the project are skipped.
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, isThere, one, read } from "./test/documents.js";

const SCRIPT = "make-submission.ps1";
const leftOut = () => [...one(SCRIPT, /\r\n\$LeftOut = @\(\r\n([\s\S]*?)\r\n\)\r\n/).matchAll(/^ {4}'([^']+)'/gm)]
  .map((found) => found[1]);
const inTheProject = isThere(".git");                       // a folder, or in a worktree a file

test("the script leaves out what its one list names, counts what the archive holds, and says what is missing", () => {
  expect(leftOut()).toHaveLength(3);
  const script = read(SCRIPT);
  // git's own pathspecs - never .gitattributes: a plain `git archive` stays whole
  expect(script).toContain("$pathspecs = @('.') + @($LeftOut | ForEach-Object { \":(exclude)$_\" })\r\n");
  expect(script).toContain("git archive --format=zip --output=$out $Ref '--' $pathspecs\r\n");
  expect(read(".gitattributes")).not.toMatch(/export-ignore/);
  expect(script).toContain("$zip.Entries | Where-Object { -not $_.FullName.EndsWith('/') }");
  expect(script).toContain("Left out, by this script's own list (they stay in the project):");
  expect(flat(read("README.md"))).toContain("Export the tracked tree instead (a list in the script names the few files it "
    + "leaves out):");
  // each name once in the script: in the list
  for (const path of leftOut()) expect(script.split(path)).toHaveLength(2);
});

test.skipIf(!inTheProject)("each file it leaves out is in the project (skipped in the submitted copy: they are not there)", () => {
  for (const path of leftOut()) expect(isThere(path), path).toBe(true);
});

test.skipIf(!inTheProject)("no other file of the project names one of them (skipped in the submitted copy: no git there)", () => {
  const out = leftOut();
  // by the name without its folder and its ending: how a sentence, an import or a comment would name it
  const names = out.map((path) => path.split("/").at(-1).replace(/\.(?:md|py|test\.js)$/, ""));
  expect(names).toEqual(["DEMO_RUN_GUIDE", "test_demo_run_guide", "DemoRunGuide"]);
  const naming = execFileSync("git", ["grep", "-l", "-I", "-F", ...names.flatMap((name) => ["-e", name])],
    { cwd: join(process.cwd(), ".."), encoding: "utf-8" }).trim().split("\n");
  expect(naming.filter((path) => !out.includes(path)).sort()).toEqual(["frontend/src/SubmissionArchive.test.js", SCRIPT]);
});
