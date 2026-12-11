// Phase 8, the fix round of chat 59 (brief_p8_c59.md item 11): what the documents say of this round, held to the code.
// (a) SECURITY.md says the limit of N1562's mark (the security review's S58-4, the manager's N2401 - not built: a salt
// kept in the same browser's storage would be readable by whoever reads the entry's state). (b) SECURITY.md's sessions
// sentence says the cover's rules of this round: only while the page is shown (N2405), a screen that took the account's
// place for a while confirms nothing (S58-1), ten seconds without an answer (N2403). (c) docs/Administration.md's Users
// tab said "New accounts and resets return a one-time password, shown once for you to share" - untrue since Phase 5b:
// people are invited, and reset, by an e-mailed link and choose their own password. The documents and the code are
// read as files.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const words = (...path) => read(...path).replace(/\s+/g, " ");

test("(a) SECURITY.md says what the history's mark leaves in the browser", () => {
  expect(words("SECURITY.md")).toContain("The tab's history holds one thing more (Phase 8, N1562): each entry the "
    + "console writes in a tab's history carries a short mark made from the signed-in account's address (no address "
    + "in it); it stays in the tab's history after the sign-out, so someone with access to that browser can test an "
    + "address they guess against it.");
  expect(read("frontend", "src", "route.js")).toMatch(/export function accountMark\(email\)/);
});

test("(b) SECURITY.md's sessions sentence: shown, nothing confirmed by a screen in the account's place, ten seconds",
  () => {
    expect(words("SECURITY.md")).toContain("uncovered only by a session question asked after its return and answered "
      + "for that tab's account while the page is shown - never by an answer to a question sent before the page was "
      + "left, nor by a \"Stay\" answered late; an end or another account shows its own screen, a screen that took the "
      + "account's place only for a while (in the console: an account link's page, a sign-out the server answered "
      + "busy) confirms nothing - the account's pages drawn again are covered again until that answer - and while the "
      + "server does not answer, or has not answered within ten seconds, the cover stays and says so");
    const away = read("frontend", "src", "away.js");
    expect(away).toMatch(/document\.visibilityState !== "visible"\) return false;/);
    expect(away).toMatch(/if \(showing && unconfirmed && !isCovered\(\)\) coverAgain\(\);/);
    expect(away).toMatch(/const NO_ANSWER_MS = 10_000;/);
  });

test("(c) the Users tab: invited and reset by an e-mailed link - nobody is given a password", () => {
  const guide = words("docs", "Administration.md");
  expect(guide).not.toContain("one-time password");
  expect(guide).toContain("Nobody is given a password: a new account gets an invitation by e-mail, and a reset a "
    + "link by e-mail, with which the person chooses their own - until that link is used, the current password keeps "
    + "working.");
  const users = read("frontend", "src", "components", "ManageUsers.jsx");
  expect(users).toMatch(/inviteUser/);
  expect(users).toMatch(/sendResetLink/);
  expect(users).toContain("Their current password keeps ");
});
