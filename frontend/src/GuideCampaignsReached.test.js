// Phase 8, the code re-review's C-6 (b): the administrators' guide said a department viewer is served the campaigns "in
// which one of its people was targeted" - the server serves also those in which one of them has an event and no target
// row (backend security.py `visible_campaign_filter`, N1263 - "targeted OR has an event", kept by the user; SECURITY.md
// says it so). A viewer reading the guide was not told why a campaign with no target of theirs is listed. The guide is
// read as a file.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const guide = () => readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");

test("the guide says a department viewer's campaigns are those its people were targeted in, or have an event in", () => {
  expect(guide()).toContain("only the campaigns that reached them - those in which one of its people was targeted or "
    + "has an event recorded (events can come without a target: imported, or from the landing-page beacon).");
  expect(guide()).not.toContain("those in which one of its people was targeted. ");
});
