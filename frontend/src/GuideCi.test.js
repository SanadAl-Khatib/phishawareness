// Phase 8, the documents' follow-up (DOC2, item b): the administrators' guide says what the continuous integration runs
// - its section "Continuous integration". It said only that CI "installs the backend, runs the full test suite and
// the scoring-evaluation gate, and builds the frontend": nothing of the Postgres job, the portal's job or the audits
// (S10's note). Held here to the workflow: every job it has is named in the section by the name GitHub lists it
// under, and the events it runs on are the section's. The guide and the workflow are read as files.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const START = "## Continuous integration";

// the section, its lines joined: from its heading to the next heading of any level
function section() {
  const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
  const at = guide.indexOf(START);
  expect(at, START).toBeGreaterThan(-1);
  const next = guide.slice(at + START.length).search(/ #{2,6} /);
  return next < 0 ? guide.slice(at) : guide.slice(at, at + START.length + next);
}

test("the guide names every job of the workflow, by the name GitHub lists it under", () => {
  // a job's own name is the one `name:` indented four spaces (a step's is in a list, a service has none)
  const jobs = [...read(".github", "workflows", "ci.yml").matchAll(/^ {4}name: (.+)$/gm)].map((found) => found[1].trim());
  expect(jobs.length).toBeGreaterThan(5);
  const text = section();
  for (const name of jobs) expect(text, name).toContain(`| ${name} |`);
});

test("it runs on every push to main, every pull request and by hand - as the section says", () => {
  const workflow = read(".github", "workflows", "ci.yml");
  expect(workflow).toMatch(/\n {2}push:\n {4}branches: \[main, master\]\n/);
  expect(workflow).toMatch(/\n {2}pull_request:\n/);
  expect(workflow).toMatch(/\n {2}workflow_dispatch:\n/);
  expect(section()).toContain("runs on every push to `main` (or `master`), on every pull request and when started by "
    + "hand");
});

// DOC2's part A (S11's N1810): the Postgres job runs the backend's Postgres-only tests and, from the portal's folder,
// the portal's - each test file it runs is named in the section, with its app's folder
test("every test file the Postgres job runs is named in the section", () => {
  const workflow = read(".github", "workflows", "ci.yml");
  const job = workflow.slice(workflow.indexOf("\n  postgres:\n"), workflow.indexOf("\n  portal:\n"));
  const steps = job.split("\n      - name: ").filter((step) => /python -m pytest /.test(step));
  expect(steps.length).toBeGreaterThan(1);
  const text = section();
  for (const step of steps) {
    const folder = /\n {8}working-directory: (\w+)\n/.exec(step)?.[1] ?? "backend";    // the job's own default
    const file = /python -m pytest (\S+\.py)/.exec(step)[1];
    expect(text, `${folder}/${file}`).toContain(`\`${folder}/${file}\``);
  }
});
