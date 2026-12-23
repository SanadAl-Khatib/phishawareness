// Phase 8, the documents' last follow-up (DOC3, chat 57 - DOC2's part B, items 3 and 5): `docs/INTEGRATIONS_GUIDE.md`
// says what Import users and Sync now do with a record whose text holds a NUL character - passed over, the rest
// synced, counted on its own and said on the line that says the sync's result (S11's N1816 with S12's N1827 and N2028;
// C15's N1941 and N1949). Held here to the code that does it - the servers' counts and the console's words - so a
// change there fails here until the guide follows. The guide is read as a file, its lines joined.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { one } from "./test/documents.js";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const guide = read("docs", "INTEGRATIONS_GUIDE.md").replace(/\s+/g, " ");
// a fact of the code, as a pattern: spaces around its parts may change, a line may gain or lose a neighbour
const holds = (text, pattern) => expect(text, String(pattern)).toMatch(pattern);
// the console's words, as the guide quotes them (`<n>` for a number)
const said = (counts, source, more = "") => `"Not synced: ${counts} - a text of theirs in ${source} holds a NUL character `
  + `(0x00) or is too long, so it cannot be stored${more}. The server log says which."`;

test("the console's words for what a sync could not take are one function's", () => {
  const util = read("frontend", "src", "components", "integration", "util.jsx");
  holds(util, /`Not synced: \$\{left\.join\(" and "\)\} - a text of theirs in \$\{source\} holds a NUL character \(0x00\) `\s*\+\s*`or is too long, so it cannot be stored\$\{more\}\. The server log says which\.`/);
  holds(util, /counts\.filter\(\(\[n\]\) => n > 0\)/);                 // a count of 0 is not said
});

test("Import users: skipped - no address, or a new disabled account; a text with a NUL - passed over, counted, said", () => {
  const sync = read("backend", "app", "integrations", "directory_sync.py");
  holds(sync, /"skipped": a record left out by design \(no address; a new one whose account is disabled\)/);
  expect(sync.match(/counts\["skipped"\] \+= 1/g)).toHaveLength(2);
  holds(sync, /if not email:\s*counts\["skipped"\] \+= 1/);
  holds(sync, /held = next\(\(field for field, value in d\.items\(\) if _holds_nul\(value\)\), None\)\s*if held:\s*log\.warning\("directory record %s not synced/);
  holds(sync, /counts\["not_synced"\] \+= 1\s*continue/);
  const panel = read("frontend", "src", "components", "integration", "DirectoryPanel.jsx");
  holds(panel, /notSyncedSaid\(\[\[r\.not_synced, "user\(s\)"\]\], "the directory"\)/);
  holds(panel, /skipped \(of \$\{r\.total\}\)\.\$\{left \? ` \$\{left\}` : ""\} Recompute to score new hires\./);
  expect(guide).not.toContain("upserts the whole directory");
  expect(guide).toContain("**Import users** writes the directory into the staff list and says how many people were new, "
    + "updated and skipped (a record with no address, or a new one whose account is disabled), of how many. A record "
    + "with a text that holds a NUL character (0x00), which cannot be stored, is passed over and the rest is imported; "
    + `the line then says how many, ${said("<n> user(s)", "the directory")} Then run a **Recompute**`);
});

test("Sync now: a recipient or a campaign whose text holds a NUL - passed over, named in the log, counted, said", () => {
  const sync = read("backend", "app", "integrations", "gophish_sync.py");
  holds(sync, /out\["recipients_not_synced"\]\s*\+=\s*len\(left\)/);    // each recipient left out of its campaign
  holds(sync, /out\["campaigns_not_synced"\]\s*\+=\s*1/);               // a campaign not synced
  const panel = read("frontend", "src", "components", "integration", "GoPhishSyncPanel.jsx");
  holds(panel, /notSyncedSaid\(\[\[r\.recipients_not_synced, "recipient\(s\)"\], \[r\.campaigns_not_synced, "campaign\(s\)"\]\],\s*"GoPhish", r\.campaigns_not_synced > 0 \? GIVEN_NONE : ""\)/);
  const none = one("frontend/src/components/integration/GoPhishSyncPanel.jsx", /\nconst GIVEN_NONE = "([^"]+)";/);
  holds(panel, /<Icon name="recompute" \/>Sync now</);
  expect(guide).toContain("A recipient or a campaign that GoPhish sends with a text holding a NUL character (0x00), "
    + "which cannot be stored, is passed over and named in the server log, and the rest is synced. The line after "
    + `**Sync now** says how many: ${said("<n> recipient(s) and <m> campaign(s)", "GoPhish", none)} (one count alone when the `
    + "other is 0; without campaigns the words about them are left out).");
});
