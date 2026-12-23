// Phase 9b, chat 64 (its Gate 1 page's 6.2 and 9, item 5): the scoring formula as the documents and the console write
// it. The typography commit of 14 September 2026 (e7c3411) turned the formula's multiplication dots into minus signs -
// the specification's "r - w" and "0.5-peak + 0.5-average", the administrators' guide's "sum(r-w)/sum(w)" and
// "HRS_BLEND_ALPHA-peak + (1-alpha)-average", the console's Settings "alpha-peak + (1-alpha)-average", a comment of
// the evaluation - so a product read as a difference. Each document writes a product as it writes "r = CD x T", the
// console as the guide that describes it, the code as the engine does ("r*w"). The guide called the average the
// default; the server's default is the blend. The formula is held here to the engine that computes it
// (backend/app/scoring/engine.py), its defaults to backend/app/config.py. The half-life is 180 days - the user's
// answer 1 at Phase 9b's Gate 1 (15 December 2026), on the team's study of the weights. The documents and the code
// are read as files; the console's Settings are rendered (only fetch is replaced).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { page } from "./test/signInCountries.jsx";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
// a product written as a difference: "r - w", "sum(r-w)", "0.5-peak", "alpha-peak", "(1-alpha)-average"
const MINUS_FOR_TIMES = [/\br ?- ?w\b/, /[\w.)]-(?:peak|average)\b/];
// the average divided by the weights' sum alone - the evidence floor left out: "sum(r x w)/sum(w)", "/ sumw"
const UNFLOORED = /\/ ?(?:sum\(w\)|sumw\b)/;
// every document and source that writes the formula
const FORMULA_FILES = [["docs", "Capstone2_Spec.md"], ["docs", "Administration.md"], ["docs", "Evaluation.md"],
  ["README.md"], ["frontend", "src", "components", "ManageSettings.jsx"], ["backend", "eval", "scenarios.py"],
  ["backend", "app", "scoring", "engine.py"], ["backend", "app", "scoring", "constants.py"]];
// the server's defaults for the headline (config.py): the aggregation and the blend's alpha
const defaults = () => {
  const config = read("backend", "app", "config.py");
  const [, mode] = /\n {4}HRS_AGGREGATION: str = os\.getenv\("HRS_AGGREGATION", "(\w+)"\)\n/.exec(config);
  const [, alpha] = /\n {4}HRS_BLEND_ALPHA: float = float\(os\.getenv\("HRS_BLEND_ALPHA", "([\d.]+)"\)\)\n/
    .exec(config);
  return { mode, alpha: Number(alpha) };
};
// the engine's blend (engine.weigh(), the one place layer 3 is written since Phase 9c's C1; alpha held to 0..1)
const BLEND = "\n    blend = alpha * hrs_peak + (1 - alpha) * hrs_average\n";
// the engine's evidence floor (constants.py): the least the weights' sum is taken as
const evidenceFloor = () => {
  const [, floor] = /\nEVIDENCE_FLOOR = ([\d.]+)\n/.exec(read("backend", "app", "scoring", "constants.py"));
  return Number(floor);
};

describe("the specification's Layer 3", () => {
  const spec = () => read("docs", "Capstone2_Spec.md");

  test("writes each product with an x, as it writes r = CD x T - never with a minus sign", () => {
    expect(spec()).toContain("Each campaign's decayed residual is `r x w`, `w = 0.5^(age_days / 180)`");
    expect(spec()).toContain("`HRS_average = sum(r x w) / max(sumw, 1)` (the evidence floor makes a lone stale "
      + "failure fade in absolute terms) and `HRS_peak = max(r x w)` (worst residual today). Default headline: "
      + "`HRS = 0.5 x peak + 0.5 x average` (blend;");
    for (const sign of MINUS_FOR_TIMES) expect(spec()).not.toMatch(sign);
  });

  test("names the half-life of 180 days, and why it is no longer 90", () => {
    expect(spec()).toContain("(180-day half-life; it was 90 days until December 2026, when the team's study of the "
      + "weights changed it, which `docs/Evaluation.md` records)");
    expect(spec()).not.toMatch(/90-day half-life|age_days \/ 90\b/);
  });

  // Phase 9c (N3660, Doc-f): the send dates a local run's campaign, so a run made days before it is as old as its send
  test("says from when a campaign's age counts: its date, a local run's send - as the send and the scores have it", () => {
    const SAID = "A campaign's age counts from its date; a local run's from its send.";
    expect(spec()).toContain(SAID);
    expect(read("frontend", "src", "components", "ScoreCalculation.jsx").replace(/\s+/g, " ")).toContain(SAID);
    expect(read("docs", "Administration.md").replace(/\s+/g, " ")).toContain("A run's age counts from its send, however "
      + "long before that it was made.");
    const runs = read("backend", "app", "api", "sim_runs.py");
    const send = runs.slice(runs.indexOf("\ndef send_run("), runs.indexOf("\ndef _record_sent("));
    expect(send).toMatch(/\n {4}campaign\.created_at = now\b/);
    expect(read("backend", "app", "scoring", "service.py")).toMatch(/campaign_date=\w+\.created_at/);
  });

  test("as the engine computes it, and with config.py's defaults for the headline", () => {
    const engine = read("backend", "app", "scoring", "engine.py");
    // w halves every half-life; r x w is each campaign's residual, summed over the weights' sum floored at 1 (the
    // average) or taken at its largest (the peak); the blend mixes the two
    expect(engine).toContain("\n        w = 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)\n");
    expect(engine).toMatch(/\n {8}rw, rw_si = nr \* w, ns \* w\n {8}residuals\.append\(rw\) .*\n {8}num \+= rw\n {8}num_sus \+= rw_si\n {8}den \+= w\n/);
    expect(engine).toContain("\n    den_f = max(den, C.EVIDENCE_FLOOR)\n");
    expect(read("backend", "app", "scoring", "constants.py")).toContain("\nEVIDENCE_FLOOR = 1.0\n");
    expect(engine).toContain("\n    hrs_average = max(0.0, min(num / den_f, 100.0))\n");
    expect(engine).toContain("\n        worst = max(residuals)\n");
    expect(engine).toContain("\n        hrs_peak = max(0.0, min(worst, 100.0))\n");
    expect(engine).toContain(BLEND);
    expect(engine).toContain('\n    elif mode == "blend":\n        hrs = blend\n');      // the blend mode's HRS is it
    // the default headline: the server's default aggregation and alpha, as the specification writes them
    const { mode, alpha } = defaults();
    expect(mode).toBe("blend");
    expect(spec()).toContain(`Default headline: \`HRS = ${alpha} x peak + ${1 - alpha} x average\` (${mode};`);
  });
});

describe("the administrators' guide's score calibration", () => {
  const START = "## Score calibration (HRS aggregation)";
  // the section, its lines joined: from its heading to the next heading of any level
  const section = () => {
    const guide = read("docs", "Administration.md").replace(/\s+/g, " ");
    const at = guide.indexOf(START);
    expect(at, START).toBeGreaterThan(-1);
    const next = guide.slice(at + START.length).search(/ #{1,6} /);
    return next < 0 ? guide.slice(at) : guide.slice(at, at + START.length + next);
  };

  test("calls the server's default - the blend - the default, and no other mode", () => {
    const { mode } = defaults();
    expect(mode).toBe("blend");
    // docker-compose.yml passes the same default on
    expect(read("docker-compose.yml")).toContain(`\n      HRS_AGGREGATION: \${HRS_AGGREGATION:-${mode}}\n`);
    expect([...section().matchAll(/- `(\w+)` \(the default\): /g)].map((found) => found[1])).toEqual([mode]);
  });

  test("writes each product with an x, as the guide writes r = CD x tier - never with a minus sign", () => {
    const { alpha } = defaults();
    expect(section()).toContain("- `average`: the decay-weighted mean, `sum(r x w)/max(sum(w), 1)`. The evidence "
      + "floor makes a lone, stale failure fade in absolute terms, where it would otherwise score as if it happened yesterday. "
      + "This is the original specification's way. A single severe failure is diluted by the person's other scored campaigns, one "
      + "whose email they only opened among them. A campaign they were only sent is not scored, so it dilutes nothing.");
    expect(section()).toContain("- `blend` (the default): `HRS_BLEND_ALPHA x peak + (1-alpha) x average`, with "
      + `alpha ${alpha} unless set.`);
    const guide = read("docs", "Administration.md");
    expect(guide.replace(/\s+/g, " ")).toContain("Campaign risk `r = CD x tier`");
    for (const sign of MINUS_FOR_TIMES) expect(guide).not.toMatch(sign);
    expect(read("backend", "app", "scoring", "engine.py")).toContain(BLEND);
  });

  test("writes the average with the engine's evidence floor, and what the floor does in the guide's own words - "
    + "never without it", () => {
    // Phase 9b, chat 65 (the MLE review's M7): the guide wrote the average as sum(r x w)/sum(w) - no floor; the
    // engine divides by the weights' sum taken as at least EVIDENCE_FLOOR, as the specification's Layer 3 writes it
    const engine = read("backend", "app", "scoring", "engine.py");
    expect(engine).toContain("\n    den_f = max(den, C.EVIDENCE_FLOOR)\n");
    expect(engine).toContain("\n    hrs_average = max(0.0, min(num / den_f, 100.0))\n");
    const floor = evidenceFloor();
    expect(section()).toContain(`decay-weighted mean, \`sum(r x w)/max(sum(w), ${floor})\`. The evidence floor `
      + "makes a lone, stale failure fade in absolute terms, where it would otherwise score as if it happened yesterday.");
    // what the floor does, as the guide's recalibration note says it and the specification
    expect(read("docs", "Administration.md").replace(/\s+/g, " ")).toContain(`An evidence floor (sumw floored at `
      + `${floor}) makes a lone, stale failure fade in absolute terms.`);
    expect(read("docs", "Capstone2_Spec.md")).toContain(`\`HRS_average = sum(r x w) / max(sumw, ${floor})\` (the `
      + "evidence floor makes a lone stale failure fade in absolute terms)");
    expect(section()).not.toContain("`sum(r x w)/sum(w)`");
    expect(section()).not.toMatch(UNFLOORED);
  });
});

// H-c (the manager's, 22 December 2026): both said that a full compromise is Critical on any tier. What everything done on a
// sign-in page comes to is worked out here from constants.py, as its vector_max_depth does: of two steps that exclude each
// other (SCORES_ONLY_WITHOUT: typing and sending) the larger - the form sent is the deepest
test("everything done on a sign-in page: High on Tiers 1 and 2, Critical on Tier 3 - the specification and constants.py", () => {
  const constants = read("backend", "app", "scoring", "constants.py");
  const found = (pattern) => pattern.exec(constants)[1];
  const points = Object.fromEntries([...found(/\nCD_POINTS = \{([\s\S]*?)\n\}/).matchAll(/"(\w+)": (\d+)/g)]
    .map(([, name, n]) => [name, Number(n)]));
  const steps = [...found(/\n {4}"credential_harvest": \[([^\]]*)\]/).matchAll(/"(\w+)"/g)].map(([, name]) => name);
  const smaller = [...found(/\nSCORES_ONLY_WITHOUT = \{([^}]*)\}/).matchAll(/"(\w+)": "(\w+)"/g)]
    .filter(([, ...pair]) => pair.every((name) => steps.includes(name)))
    .map(([, kind, other]) => (points[kind] <= points[other] ? kind : other));
  expect(read("backend", "app", "scoring", "engine.py")).toContain('\n    if "typed_no_submit" in types and '
    + 'C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:\n        add("typed_no_submit", ');
  const depth = steps.filter((name) => !smaller.includes(name)).reduce((sum, name) => sum + points[name], 0);
  const cap = Number(found(/\nCAMPAIGN_RISK_CAP = ([\d.]+)\n/));
  const tiers = [...found(/\nTIER_SEVERITY = \{([^}]*)\}/).matchAll(/(\d): ([\d.]+)/g)].map(([, , weight]) => Number(weight));
  const bands = [...found(/\nBANDS = \[([\s\S]*?)\n\]/).matchAll(/\((\d+), \d+, "(\w+)"\)/g)];
  // a band runs from its first figure up to the next band's (engine.band_for)
  const bandOf = (r) => bands.filter(([, from]) => r >= Number(from)).at(-1)[2];
  const [one, two, three] = tiers.map((weight) => Math.min(depth * weight, cap));
  expect([one, two, three].map(bandOf)).toEqual(["High", "High", "Critical"]);
  const said = `Everything done on a sign-in page is depth ${depth}, so r is ${one.toFixed(1)} on Tier 1 and ${two.toFixed(1)} on `
    + `Tier 2, both High, and ${three.toFixed(1)} on Tier 3, Critical.`;
  const joined = { "the specification": read("docs", "Capstone2_Spec.md").replaceAll("`", ""),
    "constants.py": constants.replace(/\n# ?/g, " ") };
  for (const [where, text] of Object.entries(joined)) {
    expect(text.replace(/\s+/g, " "), where).toContain(said);
    expect(text, where).not.toMatch(/full\s+compromise is Critical/i);
  }
});

test("the root .env.example calls the server's default - the blend - the default, its formula as the guide's", () => {
  // Phase 9b, chat 65: it called the average the default, as the guide did before ad81bfa
  const { mode, alpha } = defaults();
  const example = read(".env.example");
  expect([...example.matchAll(/\n# {3}(\w+) +\(default\) /g)].map((found) => found[1])).toEqual([mode]);
  expect(example).toContain("\n#   blend    (default) HRS_BLEND_ALPHA x peak + (1-alpha) x average\n");
  expect(example).toContain(`\nHRS_AGGREGATION=${mode}\nHRS_BLEND_ALPHA=${alpha}\n`);
});

test("the README names the 180-day half-life", () => {
  const readme = read("README.md");
  expect(readme.replace(/\s+/g, " ")).toContain(" 3. Decayed aggregate. A campaign's weight halves every 180 days "
    + "(a 180-day half-life).");
  expect(readme).not.toMatch(/90-day half-life/);
});

test("the console's Settings show administrators the blend with multiplication signs, as the engine has it", async () => {
  page();
  const blend = (await screen.findByRole("radio", { name: /^Blend/ })).closest("label");
  expect(within(blend).getByText("Blend")).toBeInTheDocument();
  expect(within(blend).getByText("alpha x peak + (1-alpha) x average. Balances the worst event against the overall "
    + "pattern.")).toBeInTheDocument();
  const panel = screen.getByRole("heading", { name: "Scoring model" }).closest(".panel");
  for (const sign of MINUS_FOR_TIMES) expect(panel.textContent).not.toMatch(sign);
  expect(read("backend", "app", "scoring", "engine.py")).toContain(BLEND);
});

test("no document or source of the formula writes a product as a minus sign", () => {
  for (const file of FORMULA_FILES) {
    for (const sign of MINUS_FOR_TIMES) expect(read(...file), file.join("/")).not.toMatch(sign);
  }
  // the evaluation's comment writes the average as the engine's docstring does - the weights' sum floored at 1 -
  // and the docstring writes the engine's peak and blend too (Phase 9b, chat 65: it said sum(r*w)/sum(w) alone)
  const engine = read("backend", "app", "scoring", "engine.py");
  expect(engine).toContain("\n             HRS_average = sum(r*w) / max(sumw, 1)    the evidence floor fades\n");
  expect(engine).toContain("\n             HRS_peak    = max(r*w)                   the worst residual today\n");
  expect(engine).toContain("\n             HRS = alpha*HRS_peak + (1-alpha)*HRS_average   the blend, the\n");
  expect(engine).not.toContain("HRS = sum(r*w)/sum(w)");
  const scenarios = read("backend", "eval", "scenarios.py");
  expect(scenarios).toContain("RELATIVE to each other: sum(r*w) / max(sumw, 1)\n");
  // ... and why its two campaigns: the floor plays no part there, a lone campaign fades (docs/Evaluation.md, E1)
  expect(scenarios.replace(/\n {4}# /g, " ")).toContain("sum to more than 1, so the evidence floor plays no "
    + "part. A lone campaign would fade instead, in absolute terms: the floor takes the total weight as at least "
    + "1, so a person's only campaign scores its risk times its weight, which halves every 180 days");
  expect(scenarios).not.toContain("cancels the weight for a lone campaign");
});

test("no document or source of the formula divides by the weights' sum without the evidence floor", () => {
  // Phase 9b, chat 65 (the MLE review's M7): the administrators' guide was the last to write it so
  for (const file of FORMULA_FILES) expect(read(...file), file.join("/")).not.toMatch(UNFLOORED);
  expect(read("backend", "app", "scoring", "engine.py")).toContain("\n    den_f = max(den, C.EVIDENCE_FLOOR)\n");
});

describe("the evaluation's threats to validity, and its record of the weight study", () => {
  // section 2 (E1), its lines joined: the threats paragraph after its heading, the study's record after its own
  const e1 = () => {
    const text = read("docs", "Evaluation.md").replace(/\s+/g, " ");
    const [from, to] = [text.indexOf("## 2. E1: scoring validity"), text.indexOf("## 3. E2: tracking accuracy")];
    expect(from).toBeGreaterThan(-1);
    expect(to).toBeGreaterThan(from);
    return text.slice(from, to);
  };
  const STUDY = "### The study of the weights (December 2026)";

  test("says the headline is the blend and that a lone campaign fades - two choices, as section 8 counts them", () => {
    const { mode, alpha } = defaults();
    const threats = e1().slice(e1().indexOf("### Threats to validity"), e1().indexOf(STUDY));
    expect(threats).toBe("### Threats to validity The scenarios show that the model is sensible and consistent with "
      + "itself. They do not show that its numbers match how likely a real person is to be caught. That takes a "
      + "comparison with real outcomes, which is future work. The scenarios work out the HRS as the average, the "
      + `engine's own default, while the platform's default is the ${mode}. All ten also pass with the blend and with `
      + "the peak. Two choices in the model explain much of what the scores look like: - Most people score low. By "
      + `default the headline HRS is the ${mode} (\`HRS_AGGREGATION=${mode}\`, alpha ${alpha}). Half of it is the `
      + "decay-weighted average, which spreads one serious failure over all of the person's scored campaigns (each "
      + "campaign with an event of theirs beyond the send, an open or a report too). The other half is the peak, the "
      + "worst campaign after its age is counted; it keeps a recent failure in view. - A single campaign fades too. "
      + "The evidence floor takes the total weight as at least 1, so a person's only campaign scores its risk times "
      + "its weight, which halves every 180 days. In a plain weighted mean the weight would cancel out. Both follow "
      + "the agreed formula. The half-life, the floor and the points can be changed in "
      + "`backend/app/scoring/constants.py`; the aggregation with `HRS_AGGREGATION` and `HRS_BLEND_ALPHA` or, for one "
      + "organisation, in the console's Settings. ");
    expect(read("docs", "Evaluation.md")).not.toMatch(/does not decay|consequences of HRS being a decay-weighted/);
    // section 8 still points at the two choices
    expect(read("docs", "Evaluation.md").replace(/\s+/g, " "))
      .toContain("It inherits the two modelling choices of section 2 and is no evidence about a real population.");
    // as the code has it: a campaign is scored only with an event of the person's; the weights' sum floored at 1
    const service = read("backend", "app", "scoring", "service.py");
    expect(service).toContain("\n        if not n:\n            return None\n");
    expect(service).toContain("\n            if cs is None:\n                continue\n");
    expect(read("backend", "app", "scoring", "engine.py")).toContain("\n    den_f = max(den, C.EVIDENCE_FLOOR)\n");
    expect(read("backend", "app", "scoring", "constants.py")).toContain("\nEVIDENCE_FLOOR = 1.0\n");
  });

  test("records what the study tested, what was kept and why, and what goes to Phase 9c - on synthetic data", () => {
    const study = e1().slice(e1().indexOf(STUDY));
    expect(e1().indexOf(STUDY)).toBeGreaterThan(e1().indexOf("### Threats to validity"));
    for (const said of [
      "#### What was tested Can learned weights, or our own formula with other weights, rank people better than ours "
        + "does? Saad Thibian, a member of the team, studied this on a synthetic sample: one simulated company of "
        + "12,000 people from our own simulator, no real staff.",
      "The weights were chosen on the campaigns of January-April 2026 and judged on those of May-October.",
      "- His scripts, run again: 445 of his 502 result fields agree to four decimals. The other 57 all belong to one "
        + "model, gradient boosting.",
      "On the test campaigns its correlation was 0.505 with our HRS and 0.553 with our Susceptibility Index, both at "
        + "the 90-day half-life (0.547 and 0.591 at 180 days). With his retuned formula, the best of his approaches, "
        + "it was 0.628.",
      "three of them put 0.9 %, 4.4 % or 0.1 % of the test rows in High or Critical (0.7 % with our weights at the "
        + "90-day half-life). A choice between such sets is a choice about the bands, not about accuracy.",
      "Of the 11,670 active people, 461 are flagged (High or Critical) at the 90-day half-life and 481 at 180 days. "
        + "Under his four changes together (a half-life of 365 days, the average only, no reporting credit, and "
        + "ignored campaigns as zero risk) it would be 14.",
      "- The half-life went from 90 to 180 days; he had proposed 365. On the test campaigns the gain in ranking holds "
        + "for A (+0.0044). For B, the HRS's own question, it does not: it is +0.0043, but its 95 % range when people "
        + "and campaigns are drawn again, [-0.0009, +0.0119], reaches below zero. So 180 was not chosen over 90 for "
        + "its ranking. A longer half-life lets a score rest on more evidence.",
      "On the test campaigns it adds nothing over 180 (on the validation campaigns it is slightly better), and 180 "
        + "follows a person's change sooner. Under 365 days 147 people stay flagged for 30 days, which is when the "
        + "portal by default asks for an in-person session, against 109 under 180 and 71 under 90.",
      "the Susceptibility Index's correlation with the truth rises from 0.553 to 0.591.",
      "- The HRS stays the blend. The average alone ranks worse.",
      "141 instead of 461 under the average alone (at the 90-day half-life), 14 under his four changes. Of the 721 "
        + "people who gave away a password or a secret in the last month, 418 are flagged at the 90-day half-life; "
        + "under his four changes 14 would be.",
      "- The credit of -10 for reporting stays. Dropping it alone changes nothing that holds, and his own logistic "
        + "regression finds that reporting protects.",
      "- The points and the tiers stay as they are. The seven other numbers of his search carry little, and his "
        + "reversed tiers would turn the HRS into the Susceptibility Index.",
      "A campaign the person was sent and ignored counts as zero risk, in the Susceptibility Index only, from 7 days "
        + "after the send.",
      "In the HRS an ignored campaign counts nothing, because there it would dilute a recent dangerous failure.",
      "The data is synthetic: one simulated company, one simulator. How real staff forget, improve or decline is "
        + "unknown, and the half-life is the most exposed to it.",
      // the measure, and what the gains are gains over (the record of 15 December 2026)
      "the AUC says how often the score had put the first above the second, so 0.5 is chance and 1 is perfect. Our "
        + "HRS of that time, with a half-life of 90 days, had 0.646 for A and 0.715 for B.",
    ]) expect(study, said.slice(0, 40)).toContain(said);
  });

  test("says which half-life each figure is of, and that the half-life's gain does not hold for B - never the old "
    + "words", () => {
    // Phase 9b, chat 65 (the MLE review's M5): the record gave the 90-day product's figures as "our HRS" and as
    // "today's" while the product is at 180 days (2c9e393), and the half-life's gain on test for A alone - not
    // that for B, the HRS's own question, it does not hold (the Gate 1 page's 4.1)
    const study = e1().slice(e1().indexOf(STUDY));
    for (const old of [
      "0.505 with our HRS, 0.553 with our Susceptibility Index and 0.628 with his retuned formula",
      "(today 0.7 %)", "461 are flagged (High or Critical) today", "418 are flagged today",
      "holds for A (+0.0044 in ranking); 365 adds nothing over it",
      // the MLE review's T4: "sooner" is so only against 365 - the reason against 90 is more evidence (the Gate 1
      // page's 4.1) - and 141 against 461 are the 90-day figures
      "So 180 was not chosen for its ranking: it was chosen because it follows change sooner",
      "and follows a person's change later",
      "141 people instead of 461 under the average alone, 14",
    ]) expect(study, old).not.toContain(old);
    expect(study).not.toMatch(/holds for (?:B|both|A and B)\b/);
    // no measured figure is "today's": each "today" left is of the weights the formula has now, in the learned values'
    // table and its two sentences (Phase 9c, Doc6; its cells are held to constants.py and learned.py by the backend's
    // test_evaluation_document.py)
    expect(study.match(/\b[Tt]oday\b/g)).toEqual(["today", "today", "Today"]);
    for (const said of ["The table sets today's weights beside his.",
      "scaled so that one step equals today's value:", "| Weight | Today | Learned: who engages next |"]) {
      expect(study, said).toContain(said);
    }
  });
});
