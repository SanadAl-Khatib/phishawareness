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
// the server's defaults for the headline (config.py): the aggregation and the blend's alpha
const defaults = () => {
  const config = read("backend", "app", "config.py");
  const [, mode] = /\n {4}HRS_AGGREGATION: str = os\.getenv\("HRS_AGGREGATION", "(\w+)"\)\n/.exec(config);
  const [, alpha] = /\n {4}HRS_BLEND_ALPHA: float = float\(os\.getenv\("HRS_BLEND_ALPHA", "([\d.]+)"\)\)\n/
    .exec(config);
  return { mode, alpha: Number(alpha) };
};
const BLEND = "\n        hrs = a * hrs_peak + (1 - a) * hrs_average\n";         // the engine's blend, alpha = a

describe("the specification's Layer 3", () => {
  const spec = () => read("docs", "Capstone2_Spec.md");

  test("writes each product with an x, as it writes r = CD x T - never with a minus sign", () => {
    expect(spec()).toContain("Each campaign's decayed residual is `r x w`, `w = 0.5^(age_days / 180)`");
    expect(spec()).toContain("`HRS_average = sum(r x w) / max(sumw, 1)` (the evidence floor makes a lone stale "
      + "failure fade in absolute terms) and `HRS_peak = max(r x w)` (worst residual today). Default headline: "
      + "`HRS = 0.5 x peak + 0.5 x average` (**blend**;");
    for (const sign of MINUS_FOR_TIMES) expect(spec()).not.toMatch(sign);
  });

  test("names the half-life of 180 days, and why it is no longer 90", () => {
    expect(spec()).toContain("(180-day half-life; 90 days until Phase 9b tuned it on the team's study of the weights, "
      + "which `docs/Evaluation.md` records)");
    expect(spec()).not.toMatch(/90-day half-life|age_days \/ 90\b/);
  });

  test("as the engine computes it, and with config.py's defaults for the headline", () => {
    const engine = read("backend", "app", "scoring", "engine.py");
    // w halves every half-life; r x w is each campaign's residual, summed over the weights' sum floored at 1 (the
    // average) or taken at its largest (the peak); the blend mixes the two
    expect(engine).toContain("\n    return 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)\n");
    expect(engine).toMatch(/\n {8}residuals\.append\(nr \* w\) .*\n {8}num \+= nr \* w\n {8}num_sus \+= ns \* w\n {8}den \+= w\n/);
    expect(engine).toContain("\n    den_f = max(den, C.EVIDENCE_FLOOR)\n");
    expect(read("backend", "app", "scoring", "constants.py")).toContain("\nEVIDENCE_FLOOR = 1.0\n");
    expect(engine).toContain("\n    hrs_average = max(0.0, min(num / den_f, 100.0))\n");
    expect(engine).toContain("\n    hrs_peak = max(0.0, min(max(residuals), 100.0))\n");
    expect(engine).toContain(BLEND);
    // the default headline: the server's default aggregation and alpha, as the specification writes them
    const { mode, alpha } = defaults();
    expect(mode).toBe("blend");
    expect(spec()).toContain(`Default headline: \`HRS = ${alpha} x peak + ${1 - alpha} x average\` (**${mode}**;`);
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
    expect([...section().matchAll(/- \*\*`(\w+)`\*\* \(default\) - /g)].map((found) => found[1])).toEqual([mode]);
  });

  test("writes each product with an x, as the guide writes r = CD x tier - never with a minus sign", () => {
    const { alpha } = defaults();
    expect(section()).toContain("- **`average`** - decay-weighted mean, `sum(r x w)/sum(w)`. Faithful to the "
      + "original spec; a single severe failure is diluted by ignored campaigns.");
    expect(section()).toContain("- **`blend`** (default) - `HRS_BLEND_ALPHA x peak + (1-alpha) x average` (alpha "
      + `default ${alpha}); a tunable middle ground.`);
    const guide = read("docs", "Administration.md");
    expect(guide).toContain("Campaign risk `r = CD x tier`");
    for (const sign of MINUS_FOR_TIMES) expect(guide).not.toMatch(sign);
    expect(read("backend", "app", "scoring", "engine.py")).toContain(BLEND);
  });
});

test("the README names the 180-day half-life", () => {
  const readme = read("README.md");
  expect(readme).toContain("\n3. **Decayed aggregate** - a 180-day half-life, normalised to 0-100 and banded\n");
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
  const files = [["docs", "Capstone2_Spec.md"], ["docs", "Administration.md"], ["docs", "Evaluation.md"], ["README.md"],
    ["frontend", "src", "components", "ManageSettings.jsx"], ["backend", "eval", "scenarios.py"],
    ["backend", "app", "scoring", "engine.py"], ["backend", "app", "scoring", "constants.py"]];
  for (const file of files) {
    for (const sign of MINUS_FOR_TIMES) expect(read(...file), file.join("/")).not.toMatch(sign);
  }
  // the evaluation's comment writes it as the engine's docstring does
  expect(read("backend", "app", "scoring", "engine.py")).toContain("HRS = sum(r*w)/sum(w)");
  expect(read("backend", "eval", "scenarios.py")).toContain("RELATIVE to each other (the sum(r*w)/sum(w)\n");
});
