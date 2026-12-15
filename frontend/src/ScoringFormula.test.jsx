// Phase 9b, chat 64 (its Gate 1 page's 6.2 and 9, item 5): the scoring formula as the documents write it. The
// typography commit of 14 September 2026 (e7c3411) turned the formula's multiplication dots into minus signs - "r - w",
// "max(r - w)", "0.5-peak + 0.5-average" - so a product read as a difference. Each document writes a product as it
// writes "r = CD x T". The formula is held here to the engine that computes it (backend/app/scoring/engine.py), its
// defaults to backend/app/config.py. The half-life is 180 days - the user's answer 1 at Phase 9b's Gate 1 (15 December
// 2026), on the team's study of the weights. The documents and the code are read as files.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { describe, expect, test } from "vitest";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
// a product written as a difference: "r - w", "sum(r-w)", "0.5-peak", "alpha-peak", "(1-alpha)-average"
const MINUS_FOR_TIMES = [/\br ?- ?w\b/, /[\w.)]-(?:peak|average)\b/];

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
    expect(engine).toContain("\n        hrs = a * hrs_peak + (1 - a) * hrs_average\n");
    // the default headline: the server's default aggregation and alpha, as the specification writes them
    const config = read("backend", "app", "config.py");
    const [, mode] = /\n {4}HRS_AGGREGATION: str = os\.getenv\("HRS_AGGREGATION", "(\w+)"\)\n/.exec(config);
    const [, alpha] = /\n {4}HRS_BLEND_ALPHA: float = float\(os\.getenv\("HRS_BLEND_ALPHA", "([\d.]+)"\)\)\n/
      .exec(config);
    expect(mode).toBe("blend");
    expect(spec()).toContain(`Default headline: \`HRS = ${Number(alpha)} x peak + ${1 - Number(alpha)} x average\` `
      + `(**${mode}**;`);
  });
});
