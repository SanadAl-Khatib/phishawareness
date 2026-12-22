// Phase 9c, F-d (R11): README.md told a first-time reader to click "Create demo organization" and to sign in with one of
// the demo accounts it prints. The console has had neither since the first-run setup came (audit L8, decision F): a
// person who followed the README stopped at the second step. Its quick start is held here to what is there now - the
// API window's one-time setup code, the console's setup screen, "Load sample data" on the Organisations page, and the
// demo's own launcher - all read as files.
import { expect, test } from "vitest";
import { flat, isThere, part, read } from "./test/documents.js";

const README = "README.md";
const UI = "frontend/src/components";
const start = () => part(README, "## Quick start - Windows (one click)");

test("no demo account and no button that is not there", () => {
  expect(flat(read(README))).not.toMatch(/Create demo organi[sz]ation|demo accounts? it prints/i);
  // the console draws no such button (its sign-in's own test holds the rest: SignIn.test.jsx)
  for (const file of ["App", "Login", "Setup", "Entrance", "Organisations"]) {
    const path = file === "App" ? "frontend/src/App.jsx" : `${UI}/${file}.jsx`;
    expect(read(path), file).not.toMatch(/Create demo/i);
  }
});

test("the first start: the setup code, the setup screen, the link and the two steps", () => {
  const text = start();
  expect(text).toContain("the API window prints a one-time **setup code**");
  expect(read("Start-PhishAwareness.bat")).toMatch(/the API window prints a one-time\r\necho +SETUP CODE/);
  expect(read("backend/app/accounts/setup.py")).toContain('f"Setup code:  {code}"');
  expect(text).toContain("enter it under **Set up PhishAwareness**");
  expect(read(`${UI}/Setup.jsx`)).toContain('title="Set up PhishAwareness"');
  // where the link is without an SMTP server: a file of the development outbox
  expect(text).toContain("saved as a file in `backend\\mail_outbox`");
  expect(read("backend/app/config.py")).toMatch(
    /"MAIL_OUTBOX_DIR", str\(Path\(__file__\)\.resolve\(\)\.parents\[1\] \/ "mail_outbox"\)\)/);
  expect(text).toContain("**Set up two-step sign-in**");
  expect(read(`${UI}/SetUpTwoStep.jsx`)).toContain('title="Set up two-step sign-in"');
});

test("the sample data: the button, the page it is on, how much it makes - and no account", () => {
  const [, people, campaigns] = read("frontend/src/api.js")
    .match(/export const seedSample = \(n_employees = (\d+), n_campaigns = (\d+)\)/);
  expect(start()).toContain("On the **Organisations** page, click **Load sample data**: it makes an organisation of "
    + `${people} made-up employees and ${campaigns} campaigns, computes its scores, and makes no accounts.`);
  const page = read(`${UI}/Organisations.jsx`);
  expect(page).toMatch(/<button [^\n]*onClick=\{sample\}[^\n]*>\n\s*\{busy === "sample" \? "Loading\.\.\." : "Load sample data"\}/);
  expect(page).toMatch(/const s = await seedSample\(\);\s+try \{\s+await recompute\(s\.tenant_id\);/);
  expect(read("frontend/src/App.jsx")).toContain('organisations: { name: "Organisations",');
  // development servers only, and no logins (routes.seed_synthetic)
  expect(flat(read("backend/app/api/routes.py"))).toContain("and NO logins");
});

test("the demo of a local run: its launcher, and where its steps are", () => {
  const text = start();
  expect(text).toContain("`Start-Demo.bat`");
  expect(text).toContain('`docs/Administration.md`, "Simulations: local runs", has the steps of a run.');
  expect(read("docs/Administration.md")).toMatch(/\n## Simulations: local runs \(Phase 9c\)\n/);
  for (const file of ["Start-Demo.bat", "docs/Administration.md", "setup.bat", "Start-PhishAwareness.bat"]) {
    expect(isThere(file), file).toBe(true);
  }
  // "the API and the console alone, on a demo database of their own" (test_demo_launcher.py holds the launcher itself)
  const launcher = read("Start-Demo.bat");
  expect(launcher).toContain("%DEMO_DIR:\\=/%/phishawareness-demo.db");
  expect([...launcher.matchAll(/^start "([^"]+)"/gm)].map(([, title]) => title)).toEqual(["PhishAwareness demo - API",
    "PhishAwareness demo - console"]);
});
