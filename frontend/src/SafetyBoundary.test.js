// Phase 9c, Doc3 (decision 48 (1); TR-20, TR-29): the README said that the console "never composes, clones, sends, or
// stores a lure", and main.py, constants.py, Manage's package, the integrations guide, the GoPhish runbook, the
// evaluation plan and the tier definitions said the same in their own words. A local run composes, keeps and delivers
// one. Each now says what the platform does and where it stops. Held here: the old sentences are gone from all of
// them; the README's limits are the code's; the settings' lines in the two .env.example files are what the code - and
// docker-compose.yml - does with them.
import { expect, test } from "vitest";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";

const RUNS = "backend/app/api/sim_runs.py";
const README = "README.md";
// an .env.example, each line's leading "#" taken off and the lines joined
const comments = (path) => flat(read(path).replace(/^#/gm, ""));

test("no statement says any more that nothing here writes a lure", () => {
  const OLD = [
    [README, /never manufactures the attack|composes, clones, sends, or stores a lure/],
    ["backend/app/main.py", /does not generate lures/],
    ["backend/app/scoring/constants.py", /this entire codebase|NOT generate lures/],
    ["backend/app/api/manage/__init__.py", /Nothing here sends mail, generates lures/],
    ["docs/INTEGRATIONS_GUIDE.md", /it does not compose lures/],
    ["docs/GoPhish_Runbook.md", /^# [^#]*?This platform is the \*\*measurement layer\*\*\. GoPhish/],
    ["docs/Evaluation.md", /covers the \*\*measurement layer\*\* built here/],
    ["docs/lure_tier_definitions.md", /the platform does not generate|never generates or rates the lure/],
  ];
  for (const [path, old] of OLD) {
    const text = flat(read(path));
    expect(text, path).not.toMatch(old);
    expect(text, path).toMatch(/local runs?\b/);                 // ... and each names what does
  }
});

test("the README says the two ways, and the limits of a local run are the code's", () => {
  const scope = part(README, "## Scope & the safety boundary");
  expect(scope).toContain("**Real mailboxes: only through GoPhish.**");
  expect(scope).toContain(`at most ${number(RUNS, "MAX_PEOPLE")} active people`);
  for (const domain of words(RUNS, "RESERVED_DOMAINS")) expect(scope, domain).toContain(`\`${domain}\``);
  expect(scope).toContain("`AI_DRAFTS=off`");
  expect(scope).toContain("(`SECURITY.md`, section 5)");
  expect(read("SECURITY.md")).toContain("\n## 5. ");
  expect(part(README, "## What's built")).toMatch(/\| Local runs \(Phase 9c\) \|[^|]*Claude[^|]*`Start-Demo\.bat`[^|]*\| Prototype \|/);
  expect(isThere("Start-Demo.bat")).toBe(true);
});

test("... and its safety properties are true of the schema: secrets there are, what a target types there is not", () => {
  const scope = part(README, "## Scope & the safety boundary");
  expect(read("backend/app/db/models.py")).toMatch(/password_hash: Mapped/);
  expect(scope).not.toContain("no password/secret column anywhere in the schema");
  // an event's columns: a number, a yes or no, a time, where it came from - none for a text someone typed
  const event = one("backend/app/db/models.py", /\nclass InteractionEvent\(Base\):([\s\S]*?)\nclass /);
  expect([...event.matchAll(/^ {4}(\w+): Mapped.*= mapped_column/gm)].map((column) => column[1])).toEqual(["id", "tenant_id",
    "campaign_id", "employee_id", "event_type", "value", "breached", "occurred_at", "event_metadata"]);
  // no page of this repository checks a typed password against a breach list
  for (const page of ["instrumentation/beacon.js", "instrumentation/example_landing.html",
    "backend/app/static/beacon.js", "backend/app/static/sim_landing.html"]) {
    expect(read(page), page).not.toMatch(/pwnedpasswords|crypto\.subtle/);
  }
  expect(scope).toContain("no page in this repository makes that check");
});

test("the tier definitions and the prompt name each other", () => {
  expect(read("backend/app/ai/prompt.py")).toContain("docs/lure_tier_definitions.md");
  expect(read("docs/lure_tier_definitions.md")).toContain("`backend/app/ai/prompt.py`");
});

test("backend/.env.example: AI_DRAFTS and SIM_LANDING_BASE, as config.py and sim_runs.py take them", () => {
  const example = read("backend/.env.example");
  const said = comments("backend/.env.example");
  expect(example).toMatch(/^# AI_DRAFTS=on$/m);
  const config = "backend/app/config.py";
  const on = words(config, "SWITCH_ON").filter(Boolean);
  const off = words(config, "SWITCH_OFF");
  expect([on.sort(), off.sort()]).toEqual([["1", "on", "true", "yes"], ["0", "false", "no", "off"]]);
  expect(said).toContain("off (or 0 / false / no) = no call at all; unset, or on / 1 / true / yes = calls are allowed; "
    + "ANY OTHER value is taken as off");
  const base = one(RUNS, /\nLANDING_DEFAULT = "([^"]+)"/);
  expect(example).toMatch(new RegExp(`^# SIM_LANDING_BASE=${base.replaceAll(".", "\\.")}$`, "m"));
  // every SIM_ setting of the code has its line
  const settings = [...read(config).matchAll(/^ {4}(SIM_\w+|AI_\w+): [^=]*= os\.getenv/gm)].map((found) => found[1]);
  expect(settings).toEqual(["SIM_LANDING_BASE", "AI_DRAFTS"]);
  // the key is never a setting
  expect(example).not.toMatch(/ANTHROPIC_|sk-ant/);
});

test("the root .env.example says what docker-compose.yml does with them: it passes neither on", () => {
  const said = comments(".env.example");
  const compose = read("docker-compose.yml");
  for (const name of ["AI_DRAFTS", "SIM_LANDING_BASE"]) {
    // once compose passes one, the sentence is wrong: write its line there instead
    expect(compose, name).not.toMatch(new RegExp(`^ +${name}:`, "m"));
    expect(said).toContain(name);
  }
  expect(said).toContain("docker-compose.yml passes neither AI_DRAFTS nor SIM_LANDING_BASE to the backend, so a line for "
    + "them in this file changes nothing");
  expect(said).toContain('add AI_DRAFTS: "off" under the backend\'s environment in docker-compose.yml');
});

test("what was written new holds no long dash", () => {
  for (const text of [part(README, "## Scope & the safety boundary"), part(README, "## What's built"),
    read("backend/app/main.py").slice(0, 900), read("backend/app/scoring/constants.py").slice(0, 1500),
    comments(".env.example")]) {
    expect(text).not.toContain("\u2014");
  }
});
