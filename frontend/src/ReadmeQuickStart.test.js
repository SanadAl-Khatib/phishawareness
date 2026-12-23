// Phase 9c, F-d (R11): README.md told a first-time reader to click "Create demo organization" and to sign in with one of
// the demo accounts it prints. The console has had neither since the first-run setup came (audit L8, decision F): a
// person who followed the README stopped at the second step. Its quick start is held here to what is there now - the
// API window's one-time setup code, the console's setup screen, "Load sample data" on the Organisations page, and the
// demo's own launcher - all read as files.
import { readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, isThere, one, part, read } from "./test/documents.js";

const README = "README.md";
const UI = "frontend/src/components";
const start = () => part(README, "## Quick start on Windows");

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
  expect(text).toContain("the API window prints a one-time setup code");
  expect(read("Start-PhishAwareness.bat")).toMatch(/the API window prints a one-time\r\necho +SETUP CODE/);
  expect(read("backend/app/accounts/setup.py")).toContain('f"Setup code:  {code}"');
  expect(text).toContain("enter it under **Set up PhishAwareness**");
  expect(read(`${UI}/Setup.jsx`)).toContain('title="Set up PhishAwareness"');
  // where the link is without an SMTP server: a file of the development outbox (its text: test_readme.py)
  expect(text).toContain("Open the newest file in the folder `backend\\mail_outbox` with Notepad");
  expect(read("backend/app/config.py")).toMatch(
    /"MAIL_OUTBOX_DIR", str\(Path\(__file__\)\.resolve\(\)\.parents\[1\] \/ "mail_outbox"\)\)/);
  expect(text).toContain("**Set up two-step sign-in**");
  expect(read(`${UI}/SetUpTwoStep.jsx`)).toContain('title="Set up two-step sign-in"');
});

test("setup.bat: Python and Node.js by winget, GoPhish by its own address and only as GoPhish published it", () => {
  const setup = read("setup.ps1");
  expect([...setup.matchAll(/winget install --id (\S+)/g)].map((found) => found[1])).toEqual(["Python.Python.3.12",
    "OpenJS.NodeJS.LTS"]);
  const text = start();
  expect(text).toContain("It installs Python 3.12 and Node.js with `winget` if they are missing.");
  expect(text).toContain("It downloads GoPhish from its project on GitHub and unpacks it only if the file has the SHA-256 "
    + "that GoPhish published.");
  expect(setup).toContain("https://github.com/gophish/gophish/releases/download/");
  // compared before anything is unpacked, and a value is there to compare with
  expect(setup).toMatch(/\$sha256 = '[0-9a-f]{64}'/);
  expect(setup.indexOf("if ($came -ne $sha256)")).toBeGreaterThan(-1);
  expect(setup.indexOf("Expand-Archive")).toBeGreaterThan(setup.indexOf("if ($came -ne $sha256)"));
  // the second way to the email of step 4, the browser's page: a click from another page is refused
  expect(read("backend/app/api/routes_dev.py")).toContain('h.get("sec-fetch-site", "none") in ("none", "same-origin")');
  expect(text).toContain("Type it, because the server refuses a click from another page.");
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
  expect(read("docs/Administration.md")).toMatch(/\n## Simulations: local runs\n/);
  for (const file of ["Start-Demo.bat", "docs/Administration.md", "setup.bat", "Start-PhishAwareness.bat"]) {
    expect(isThere(file), file).toBe(true);
  }
  // "the API and the console alone, on a demo database of their own" (test_demo_launcher.py holds the launcher itself)
  const launcher = read("Start-Demo.bat");
  expect(launcher).toContain("%DEMO_DIR:\\=/%/phishawareness-demo.db");
  expect([...launcher.matchAll(/^start "([^"]+)"/gm)].map(([, title]) => title)).toEqual(["PhishAwareness demo - API",
    "PhishAwareness demo - console"]);
});

// The final security review's docs-12 and scripts-7, chat 75: both lists named files that were not there, and the start
// page left guides out
test("the two lists of the documents: every file they lead to is there, and no guide of docs/ is missing", () => {
  const start = read("docs/00_START_HERE.html");
  const page = [...start.matchAll(/href="([^"]+)"/g)].map((found) => found[1]);
  const list = [...part(README, "## Documentation").matchAll(/\]\(([^)]+)\)/g)].map((found) => found[1]);
  expect(page).toHaveLength(25);
  for (const file of page) expect(isThere(file.startsWith("../") ? file.slice(3) : `docs/${file}`), file).toBe(true);
  for (const file of list) expect(isThere(file), file).toBe(true);
  // the presenter's own page is in neither: make-submission.ps1 has its name, and no other file may
  const leftOut = one("make-submission.ps1", /\r\n\$LeftOut = @\(\r\n([\s\S]*?)\r\n\)\r\n/);
  const guides = readdirSync(join(process.cwd(), "..", "docs")).filter((name) => /\.(?:md|pdf|pptx)$/.test(name)
    && !leftOut.includes(`docs/${name}`));
  expect(guides.length).toBeGreaterThan(10);
  for (const name of guides) {
    expect(page, name).toContain(name);
    expect(list, name).toContain(`docs/${name}`);
  }
  // the project's own documents are of one day, the guides go on: both lists say which one is right (chat 78, in place of the four files of September)
  for (const text of [part(README, "## Documentation"), flat(start)]) {
    expect(text).toMatch(/December 2026/);
    expect(text).toMatch(/(?:differs from the guides above|the guides above disagree), the guides are right\./);
  }
  for (const text of [flat(read(README)), flat(start)]) expect(text).not.toMatch(/\b119\b|\bpinned-alg|double-submit/);
});
