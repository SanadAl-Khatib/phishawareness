// Phase 9c, Doc4b (the plan's section 11; decision 31 (1); D1): the administrators' guide has a section on the page "How
// this score is calculated" and on the drawer's part that adds one person's score up; and its scoring part says what an
// email a person ignored does since D1 - nothing in the HRS, a zero in the Susceptibility Index after the wait -, where
// it said that ignored campaigns dilute a failure. Held here to the console's own headings and to the engine. The guide
// is read as a file, its lines joined. (The formula's own words are ScoringFormula.test.jsx's.)
import { expect, test } from "vitest";
import { flat, number, one, part, read } from "./test/documents.js";

const GUIDE = "docs/Administration.md";
const PAGE = "frontend/src/components/ScoreCalculation.jsx";
const DRAWER = "frontend/src/components/ScoreExplanation.jsx";
const CONSTANTS = "backend/app/scoring/constants.py";
// what a component draws, not its comments
const drawn = (path) => flat(read(path).replace(/^\s*\/\/.*$/gm, ""));
const section = () => part(GUIDE, "## How this score is calculated (Phase 9c)");
const calibration = () => part(GUIDE, "## Score calibration (HRS aggregation)");

test("the page's section names each of its parts, in the page's own order and words", () => {
  const page = drawn(PAGE);
  const titles = [...page.matchAll(/<Panel title="([^"]+)">/g)].map((found) => found[1]);
  const table = page.match(/<h2 id=\{`\$\{ids\}-head`\}>([^<]+)<\/h2>/)[1];
  // the order the page mounts them in
  const mounted = [...page.slice(page.lastIndexOf('className="fade-in stack"')).matchAll(/<([A-Z]\w+) /g)]
    .map((found) => found[1]);
  // the first for a person from the drawer's link, the last when the page is opened for nobody (C7): below
  expect(mounted).toEqual(["WhatIf", "Formula", "HalfLife", "Example", "Bands", "Weights", "Notes", "WhatIfHow"]);
  const parts = [...titles.slice(0, 4), table, ...titles.slice(4)];
  expect(parts).toHaveLength(6);
  const text = section();
  const at = parts.map((title) => text.indexOf(`**${title}`));
  for (const [i, title] of parts.entries()) expect(at[i], title).toBeGreaterThan(-1);
  expect([...at].sort((a, b) => a - b)).toEqual(at);
  expect(text).toContain("It has six parts");
});

test("... who may open it, that it changes nothing, and where one person's sum is", () => {
  const text = section();
  // no `roles` in the console's list of pages: everyone who sees People
  expect(one("frontend/src/App.jsx", /\n( {2}calculation: \{[^}]*\})/)).not.toContain("roles");
  expect(text).toMatch(/everyone who sees People, a department viewer too/);
  expect(drawn(PAGE)).not.toMatch(/\b(?:post|change|save\w*)\(/i);
  expect(text).toMatch(/nothing on it changes a score/);
  const drawer = drawn(DRAWER);
  for (const words of ["How this score adds up", "Live now", "How this score is calculated"]) {
    expect(drawer, words).toContain(words);
    expect(text, words).toContain(words);
  }
  expect(text).toContain(`${number(CONSTANTS, "DECAY_HALF_LIFE_DAYS")} days (90 until Phase 9b)`);
  // the study's values are shown beside today's, never used
  expect(text).toMatch(/the formula uses none of them/);
  expect(text).toContain("`docs/Evaluation.md`");
});

test("one person's score ahead (C7): from the drawer's link, the days the page offers, what it assumes, nothing stored", () => {
  const text = section();
  const days = one("frontend/src/explainApi.js", /WHAT_IF_DAYS = \[0, ([\d, ]+)\]/).split(", ");
  expect(text).toContain(`their score today and in ${days.slice(0, -1).join(", ")} and ${days.at(-1)} days if nothing more happens`);
  const page = drawn("frontend/src/components/WhatIf.jsx");
  for (const words of ["no click, no report, no new campaign", "What makes it fall", "What time alone does not lower"]) {
    expect(page, words).toContain(words);
  }
  expect(page).toContain("Nothing of it is stored.");
  expect(text).toMatch(/no click, no report, no new campaign\. .*what makes the score fall by time alone and what does not\. Nothing of it is stored\./);
  // the drawer lists the campaigns a person was only sent, as no part of the HRS
  expect(drawn(DRAWER)).toContain("not in the HRS");
  expect(text).toMatch(/each campaign they were only sent, which is no part of the HRS/);
});

test("an ignored email, since D1: no part of the HRS - never diluting it - and a zero in the index after the wait", () => {
  const guide = flat(read(GUIDE));
  expect(guide).not.toMatch(/diluted by ignored campaigns|hides behind seven ignored emails/);
  const text = calibration();
  expect(text).toMatch(/A campaign they were only sent is not scored, so it dilutes nothing/);
  expect(text).toContain(`counts as a zero in it from ${number(CONSTANTS, "IGNORED_AFTER_DAYS")} days after the send`);
  // as the engine has it: a campaign of sends alone is split off before any score is made of it, its weight added to the
  // index's own total and to nothing of the HRS
  const service = read("backend/app/scoring/service.py");
  expect(service).toMatch(/\n {8}sent_only = ignored_campaign\(events, ctx\)[^\n]*\n {8}if sent_only is not None:\n {12}ignored\[emp_id\]\.append\(sent_only\)\n {12}continue\n/);
  const engine = read("backend/app/scoring/engine.py");
  expect(engine).toMatch(/\n {4}hrs_average = max\(0\.0, min\(num \/ den_f, 100\.0\)\)\n/);
  expect(engine).toMatch(/\n +den_si \+= w\n/);
  // the version before Phase 9c does not know the kind (after "Going back")
  expect(text).toMatch(/the version before Phase 9c does with the `sent` events/);
});

test("what was written new holds no long dash", () => {
  expect([section(), calibration()].join(" ")).not.toContain("\u2014");
});
