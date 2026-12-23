// Phase 8, the fix round of chat 59 (brief_p8_c59.md item 11): what the documents say of this round, held to the code.
// (a) SECURITY.md says the limit of N1562's mark (the security review's S58-4, the manager's N2401 - not built: a salt
// kept in the same browser's storage would be readable by whoever reads the entry's state). (b) SECURITY.md's sessions
// sentence says the cover's rules of this round: only while the page is shown (N2405), a screen that took the account's
// place for a while confirms nothing (S58-1), ten seconds without an answer (N2403). (c) docs/Administration.md's Users
// tab said "New accounts and resets return a one-time password, shown once for you to share" - untrue since Phase 5b:
// people are invited, and reset, by an e-mailed link and choose their own password. The documents and the code are
// read as files.
// The second fix round (brief_p8_c59b.md, C19's item 11 - changed on purpose): (a) gains where else the mark is read
// (S59-5, the manager's N2414) - and its pin holds App's use of the mark and that the mark holds no address (F59r-9);
// (c) the reset sentence gains its exception (S59-5); (d) the limit of "Start again" (S59-6, the manager's N2411 - not
// built); (e) a set-up's late yes signed out, and the limit when the page did not survive (N2408, N2412, N2414).
// The third fix round (brief_p8_c59c.md, C20's items 1 and 5): (d) and (e) follow the code they read, moved by item 1;
// (f) a late yes after a pasted link and the tries' limit (N2501, N2502), and the recovery codes a sign-in showed take
// their session with them (the security review's S59b-1, the manager's N2418).
// The fourth fix round (brief_p8_c59d.md, C21's item 3): (b) gains that nothing new is said while the code to go on is
// asked for - both apps (the console's N2413, the portal's F59b-3).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { LEFT_SET_UP_OUT } from "./away.js";
import { accountMark } from "./route.js";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const words = (...path) => read(...path).replace(/\s+/g, " ");

test("(a) SECURITY.md says what the history's mark leaves in the browser", () => {
  expect(words("SECURITY.md")).toContain("The tab's history holds one thing more (Phase 8, N1562): each entry the "
    + "console writes in a tab's history carries a short mark made from the signed-in account's address (no address "
    + "in it); it stays in the tab's history after the sign-out, so someone with access to that browser can test an "
    + "address they guess against it - and in a tab the browser restores later; a script on the console's own "
    + "address can read it too.");
  expect(read("frontend", "src", "route.js")).toMatch(/export function accountMark\(email\)/);
  expect(read("frontend", "src", "App.jsx")).toMatch(/whoNow = session \? accountMark\(session\.email\) : null;/);
  expect(accountMark("sam.rivers@example.test")).not.toMatch(/sam|rivers|example|@/);     // no address in it
});

test("(b) SECURITY.md's sessions sentence: shown, nothing confirmed by a screen in the account's place, ten seconds",
  () => {
    expect(words("SECURITY.md")).toContain("uncovered only by a session question asked after its return and answered "
      + "for that tab's account while the page is shown - never by an answer to a question sent before the page was "
      + "left, nor by a \"Stay\" answered late; an end or another account shows its own screen, a screen that took the "
      + "account's place only for a while (in the console: an account link's page, a sign-out the server answered "
      + "busy) confirms nothing - the account's pages drawn again are covered again until that answer - and while the "
      + "server does not answer, or has not answered within ten seconds, the cover stays and says so (but nothing new "
      + "while the code to go on is asked for: that question is the server's answer; what remains: section 5).");
    const away = read("frontend", "src", "away.js");
    expect(away).toMatch(/document\.visibilityState !== "visible"\) return false;/);
    expect(away).toMatch(/if \(showing && unconfirmed && !isCovered\(\)\) coverAgain\(\);/);
    expect(away).toMatch(/const NO_ANSWER_MS = 10_000;/);
    // chat 59's fourth round (changed on purpose): nothing new while the code question shows - both apps (the
    // console's N2413; the portal's F59b-3)
    expect(away).toMatch(/!isCovered\(\) \|\| document\.querySelector\(SHOWN_OVER\)\) return;\n {2}say\(sentence \|\| /);
    expect(read("portal", "app", "static", "js", "core.js")).toMatch(/function awayFailed\(text\)\{\s*if\(!away \|\| pause \|\|/);
  });

test("(c) the Users tab: invited and reset by an e-mailed link - nobody is given a password", () => {
  const guide = words("docs", "Administration.md");
  expect(guide).not.toContain("one-time password");
  expect(guide).toContain("Nobody is given a password: a new account gets an invitation by e-mail, and a reset a "
    + "link by e-mail, with which the person chooses their own.");
  expect(guide).toContain("Until the reset link is used, the current password keeps working (an account set aside by \"This wasn't me\" has none).");
  expect(read("backend", "app", "api", "manage", "users.py")).toContain("set_aside=u.password_hash == RESET_BY_OWNER");
  const users = read("frontend", "src", "components", "ManageUsers.jsx");
  expect(users).toMatch(/inviteUser/);
  expect(users).toMatch(/sendResetLink/);
  expect(users).toContain("Their current password keeps ");
});

test("(d) SECURITY.md: a sign-in not finished is not given up at a page left for good - Start again or a load takes it "
  + "up, its set-up showing the same key (N2411)", () => {
  expect(words("SECURITY.md")).toContain("A sign-in not finished is not given up there, though: until its time ends "
    + "(30 minutes while two-step sign-in is being set up) it can be taken up again at that browser, by \"Start again\" "
    + "or by loading the app, and its set-up shows the same key (N2411).");
  // (what is still held goes first - N2418: Entrance's set-up drops its screen, never the sign-in)
  expect(read("frontend", "src", "away.js")).toContain("if (left || !asker) {\n"
    + "    if (left) for (const entry of [...secrets]) entry.drop();\n    window.location.reload();");
  const entrance = read("frontend", "src", "components", "Entrance.jsx");
  expect(entrance).toMatch(/if \(!hasUnfinishedSignIn\(\)\) return \{ mode: "signin" \};/);
  expect(entrance).toMatch(/return signInState\(\)\.then\(/);
});

test("(e) SECURITY.md: a set-up's late yes is signed out as its own account - and the limit when the page did not "
  + "survive (N2408, N2412, N2414)", () => {
  expect(words("SECURITY.md")).toContain("(4) A set-up's yes that comes after its page was left for good is never "
    + "taken: the console signs that new session out at once, as its own account, and the cover says that two-step "
    + "sign-in was set up but its recovery codes were never shown (N2408, N2412 - refused or unanswered, it says the "
    + "browser is still signed in to it, and tries again while the page lives). When the page did not survive in the "
    + "browser's cache, though, that answer still sets the browser's session and no script is left to sign it out: it "
    + "ends by itself at its idle end.");
  const setUp = read("frontend", "src", "components", "SetUpTwoStep.jsx");
  expect(setUp).toMatch(/if \(!current\(\) \|\| isLeft\(\)\) \{/);
  expect(setUp).toMatch(/signOutLate\(profile\.email\);/);
  expect(setUp).toMatch(/const signOutLate = \(email\) => signOutLeftYes\(email, sessionProof\(\),/);
  expect(read("frontend", "src", "api.js")).toMatch(/\[AS_HEADER\]: encodeURIComponent\(email\)/);
  expect(LEFT_SET_UP_OUT).toBe("It is not shown again after you have left it. Two-step sign-in was set up, but its "
    + "recovery codes were never shown: sign in again and make new ones under Account.");
});

test("(f) SECURITY.md: a late yes after a pasted link and the tries' limit; the recovery codes a sign-in showed take "
  + "their session with them - Start again sends that sign-out before the load (N2501, N2502, N2418)", () => {
  expect(words("SECURITY.md")).toContain("at its idle end. A late yes whose screen a pasted account link had replaced "
    + "is signed out too, but a failed sign-out is then tried again without being said; no try survives a load of the "
    + "page (N2501, N2502). The recovery codes a yes in time showed at a sign-in take their session with them: when "
    + "they are dropped at a return, it is signed out the same way, with the same tries, and the cover says so when "
    + "that fails (N2418). After a leaving that led nowhere only \"Start again\" drops them, and it sends that sign-out "
    + "before the page loads afresh, without waiting for its answer; a load by any other way sends none, and that "
    + "session ends by itself at its idle end.");
  const setUp = read("frontend", "src", "components", "SetUpTwoStep.jsx");
  expect(setUp).toMatch(/if \(!current\(\) \|\| isLeft\(\)\) \{/);             // a replaced screen's yes too ...
  expect(read("frontend", "src", "away.js")).toMatch(/if \(!left \|\| leftSaid === sentence\) return;/);  // ... unsaid
  const api = read("frontend", "src", "api.js");
  expect(api).toContain("if (!gone && tries < LEFT_AGAIN_MS.length) setTimeout(attempt, LEFT_AGAIN_MS[tries++]);");
  expect(api).not.toMatch(/keepalive:\s*true/);                                 // this page's timers: none outlives it
  const entrance = read("frontend", "src", "components", "Entrance.jsx");
  expect(entrance).toContain("setSetUp({ profile, codes, proof: sessionProof() });");
  expect(entrance).toContain("signOutLeftYes(shown.profile.email, shown.proof, (gone) => leftSays(gone ? LEFT_CODES "
    + ": LEFT_CODES_IN));");
  expect(read("frontend", "src", "away.js")).toContain("    if (left) for (const entry of [...secrets]) entry.drop();");
});
