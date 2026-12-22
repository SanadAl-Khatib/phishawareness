// Phase 9c, CC-a (C4, C5 - PLAN_PHASE9C_BUILD.md section 8; 2.3: area C's calls in a module of its own): the console
// reads a person's explanation and the scoring model, each held to the shape the backend answers
// (backend/app/api/explain_schemas.py: PersonExplanationOut with each campaign's steps and caps - N3253 - and
// ScoringModelOut with the learned values by column - N3351), and a local run's (C6: RunExplanationOut). Every answer the backend gives passes; an answer of
// another shape is a failed read with the console's own sentence, never a drawer or a page that cannot be drawn. Only
// fetch is replaced.
import { describe, expect, test } from "vitest";
import { getExplanation, getRunExplanation, getScoringModel } from "./explainApi.js";
import { fakeServer, signIn } from "./test/server.js";
import {
  AHEAD, CAMPAIGNS, EXPLAINED, EXPLANATION_READ, IGNORED, MODEL, MODEL_READ, RUN_EXPLANATION_READ, RUN_SCORES, explained, explainedRun,
  ahead, onlySent,
} from "./test/explanation.js";
import { RUN, SENT } from "./test/simRuns.js";

const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
// the second campaign changed - not the peak's (c3), which the person's own check looks for
const withCampaign = (extra) => explained({ campaigns: [CAMPAIGNS[0], { ...CAMPAIGNS[1], ...extra },
  ...CAMPAIGNS.slice(2)] });
const model = (extra) => ({ ...MODEL, ...extra });
const constants = (extra) => model({ constants: { ...MODEL.constants, ...extra } });
const learned = (extra) => model({ learned: { ...MODEL.learned, ...extra } });
const values = (extra) => learned({ values: { ...MODEL.learned.values, ...extra } });
const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));

async function explanationRead(body) {
  signIn({});
  const server = fakeServer({ [EXPLANATION_READ("t1", "e1")]: { body } });
  return { server, read: getExplanation("t1", "e1") };
}
async function modelRead(body) {
  signIn({});
  const server = fakeServer({ [MODEL_READ("t1")]: { body } });
  return { server, read: getScoringModel("t1") };
}

describe("a person's explanation", () => {
  test("is read from the person's own address, and the backend's answer passes as it is", async () => {
    const { server, read } = await explanationRead(EXPLAINED);
    expect(await read).toEqual(EXPLAINED);
    expect(server.sent(EXPLANATION_READ("t1", "e1"))).toHaveLength(1);
  });

  test("every answer the backend can give passes: none stored yet, no campaign, a floor, the other modes", async () => {
    for (const body of [
      explained({ scores_as_of: null }),
      explained({ campaigns: [], sum_w: 0, average: 0, peak: 0, peak_campaign_id: null, blend: 0, hrs: 0, band: "Low",
        band_low: 0, band_high: 25, si: 0, org_risk: 0 }),
      explained({ risk_floor: 60, hrs: 60, org_risk: 60 }),
      explained({ mode: "average" }), explained({ mode: "peak" }),
      withCampaign({ report_rule: "protective" }), withCampaign({ report_rule: "partial_credit" }),
      withCampaign({ campaign_name: "" }), onlySent(),
    ]) {
      const { read } = await explanationRead(body);
      expect(await read).toEqual(body);
    }
  });

  test("some days ahead: asked for by the days, and held to them - an answer as of another day is no proper one",
    async () => {
      signIn({});
      const server = fakeServer({ [EXPLANATION_READ("t1", "e1")]: ahead() });
      expect(await getExplanation("t1", "e1", 90)).toEqual(AHEAD[2]);
      expect(await getExplanation("t1", "e1")).toEqual(AHEAD[0]);
      expect(server.sent(EXPLANATION_READ("t1", "e1")).map((r) => r.query.get("as_of_days"))).toEqual(["90", null]);
      // a server that knows no days ahead answers today's score: never drawn as one of then
      server.on(EXPLANATION_READ("t1", "e1"), { body: AHEAD[0] });
      await expect(getExplanation("t1", "e1", 90)).rejects.toThrow(NOT_PROPER);
    });

  test.each([
    ["no record", []],
    ["as of another day", explained({ as_of_days: 30 })],
    ["the person's id no text", explained({ employee_id: 1 })],
    ["another person's", explained({ employee_id: "e2" })],
    ["live_at no time", explained({ live_at: "now" })],
    ["live_at missing", without(EXPLAINED, "live_at")],
    ["scores_as_of no time", explained({ scores_as_of: "yesterday" })],
    ["campaigns no list", explained({ campaigns: {} })],
    ["a campaign no record", explained({ campaigns: [CAMPAIGNS[0], null] })],
    ["a campaign's id no text", withCampaign({ campaign_id: 3 })],
    ["a campaign's name missing", explained({ campaigns: [CAMPAIGNS[0], without(CAMPAIGNS[1], "campaign_name")] })],
    ["a tier no whole number", withCampaign({ effective_tier: 2.5 })],
    ["a tier no number", withCampaign({ effective_tier: "3" })],
    ["a vector no text", withCampaign({ vector: null })],
    ["steps no list", withCampaign({ steps: "clicked" })],
    ["a step's stage no text", withCampaign({ steps: [{ stage: 1, points: 15, words: "clicked the link" }] })],
    ["a step's points no number", withCampaign({ steps: [{ stage: "clicked", points: "15", words: "clicked" }] })],
    ["a step's words no text", withCampaign({ steps: [{ stage: "clicked", points: 15, words: null }] })],
    ["caps no list", withCampaign({ caps: null })],
    ["a cap's name no text", withCampaign({ caps: [{ what: 1, limit: 100, before: 117 }] })],
    ["a cap's limit no number", withCampaign({ caps: [{ what: "depth", limit: "100", before: 117 }] })],
    ["a cap's figure before missing", withCampaign({ caps: [{ what: "depth", limit: 100 }] })],
    ["the depth's cap no number", withCampaign({ cap: "100" })],
    ["a report rule unknown", withCampaign({ report_rule: "reported" })],
    ...["cd", "tier_weight_hrs", "tier_weight_si", "r", "age_days", "w", "rw", "share", "rw_si"].map((k) => [
      `a campaign's ${k} no number`, withCampaign({ [k]: String(CAMPAIGNS[1][k]) })]),
    ...["sum_w", "evidence_floor", "average", "peak", "alpha", "blend", "hrs", "band_low", "band_high", "si",
      "org_risk"].map((k) => [`the person's ${k} no number`, explained({ [k]: null })]),
    ["the peak's campaign no text", explained({ peak_campaign_id: 3 })],
    ["the peak's campaign not among them", explained({ peak_campaign_id: "c9" })],
    ["a mode unknown", explained({ mode: "median" })],
    ["the floor no number", explained({ risk_floor: "60" })],
    ["a band unknown", explained({ band: "Severe" })],
    ["the only sent no list", explained({ ignored: null })],
    ...[["id no text", "campaign_id", 5], ["name no text", "campaign_name", null], ["wait no number", "days_since_sent", "3"],
      ["count no yes or no", "counts", 1], ["age no number", "age_days", null], ["weight no number", "w", "1"]].map(
      ([what, key, value]) => [`one only sent: its ${what}`, onlySent({ ignored: [{ ...IGNORED[0], [key]: value }] })]),
    ["the wait no number", explained({ ignored_after_days: null })],
    ["the index's weights no number", explained({ sum_w_si: "3" })],
  ])("%s: no proper answer", async (_, body) => {
    const { read } = await explanationRead(body);
    await expect(read).rejects.toThrow(NOT_PROPER);
  });
});

describe("a run's explanation", () => {
  const read = (body) => {
    signIn({});
    const server = fakeServer({ [RUN_EXPLANATION_READ()]: { body } });
    return { server, answer: getRunExplanation("t1", "r1") };
  };
  const ana = (more) => explainedRun(SENT, [{ ...RUN_SCORES[0], ...more }, ...RUN_SCORES.slice(1)]);

  test("is read from the run's own address, and every answer the backend gives passes as it is: a run not sent yet has "
    + "no score before it, one whose people have all left has none", async () => {
    for (const body of [explainedRun(SENT), ana({ hrs_before: null, band_before: null }), ana({ risk_floor: 64.7 }),
      explainedRun(SENT, []),
      explainedRun(RUN)]) {
      const { server, answer } = read(body);
      expect(await answer).toEqual(body);
      expect(server.sent(RUN_EXPLANATION_READ())).toHaveLength(1);
    }
  });

  test.each([
    ["no record", []],
    ["another run's", explainedRun({ ...SENT, id: "r2" })],
    ["its start no time", { ...explainedRun(SENT), started_at: "today" }],
    ["its people no list", { ...explainedRun(SENT), people: {} }],
    ["a person no record", explainedRun(SENT, [null])],
    ["a person's id no text", ana({ employee_id: 1 })],
    ["the score before no number", ana({ hrs_before: "20.2" })],
    ["a score before without its band", ana({ band_before: null })],
    ["a band before without its score", ana({ hrs_before: null })],
    ["the band before unknown", ana({ band_before: "Fine" })],
    ...["hrs_now", "hrs_without_run", "run_share"].map((k) => [`${k} no number`, ana({ [k]: null })]),
    ["the band now unknown", ana({ band_now: "Severe" })],
    ["a tier there is no weight for", ana({ tier: 4 })],
    ["a tier no number", ana({ tier: "2" })],
    ["the depth no number", ana({ cd: null })],
    ["the risk no number", ana({ r: "74.1" })],
    ["a report rule unknown", ana({ report_rule: "reported" })],
    ["the floor no number", ana({ risk_floor: "64.7" })],
  ])("%s: no proper answer", async (_, body) => {
    await expect(read(body).answer).rejects.toThrow(NOT_PROPER);
  });
});

describe("the scoring model", () => {
  test("is read from the organisation's address, and the backend's answer passes as it is", async () => {
    const { server, read } = await modelRead(MODEL);
    expect(await read).toEqual(MODEL);
    expect(server.sent(MODEL_READ("t1"))).toHaveLength(1);
  });

  test("a constant it does not draw, of a number or a table of numbers, passes - and a learned value of its own",
    async () => {
      for (const body of [constants({ NEW_WEIGHT: 3 }), constants({ NEW_TABLE: { a: 1 } }),
        values({ searched: { ...MODEL.learned.values.searched, new_weight: 1 } }), learned({ caveats: [] })]) {
        const { read } = await modelRead(body);
        expect(await read).toEqual(body);
      }
    });

  test.each([
    ["no record", null],
    ["constants no record", model({ constants: [] })],
    ["a constant a text", constants({ NEW: "x" })],
    ["a table holding a text", constants({ NEW: { a: "1" } })],
    ...["DWELL_THRESHOLD_SECONDS", "CHATBOT_TURN_CAP", "CD_CAP", "REPORTED_AFTER_CLICK_MULTIPLIER",
      "PROTECTIVE_CREDIT_R", "DECAY_HALF_LIFE_DAYS", "CAMPAIGN_RISK_CAP", "EVIDENCE_FLOOR",
      "DEFAULT_ROLE_SENSITIVITY", "IGNORED_AFTER_DAYS"].map((k) => [`${k} missing`, model({ constants: without(MODEL.constants, k) })]),
    ["the half-life a table", constants({ DECAY_HALF_LIFE_DAYS: { days: 180 } })],
    ...["CD_POINTS", "TIER_SEVERITY", "TIER_SUSCEPTIBILITY", "BANDS", "ROLE_SENSITIVITY"].map((k) => [
      `${k} missing`, model({ constants: without(MODEL.constants, k) })]),
    ["the points a number", constants({ CD_POINTS: 15 })],
    ...Object.keys(MODEL.constants.CD_POINTS).map((k) => [`the points of ${k} missing`,
      constants({ CD_POINTS: without(MODEL.constants.CD_POINTS, k) })]),
    ...["1", "2", "3"].flatMap((k) => [[`Tier ${k}'s severity missing`,
      constants({ TIER_SEVERITY: without(MODEL.constants.TIER_SEVERITY, k) })],
    [`Tier ${k}'s susceptibility missing`,
      constants({ TIER_SUSCEPTIBILITY: without(MODEL.constants.TIER_SUSCEPTIBILITY, k) })]]),
    ...["Low", "Moderate", "High", "Critical"].map((k) => [`the band ${k} missing`,
      constants({ BANDS: without(MODEL.constants.BANDS, k) })]),
    ["a mode unknown", model({ mode: "median" })],
    ["alpha no number", model({ alpha: "0.5" })],
    ["learned missing", without(MODEL, "learned")],
    ["learned no record", model({ learned: [] })],
    ["the source no text", learned({ source: null })],
    // by hand: February 2026 has 28 days, no year has a 13th month - drawn, the first was "Mar 3, 2026", the second a
    // page that could not be drawn (the eleventh check's TS-3)
    ["the date a day that does not exist", learned({ date: "2026-02-31" })],
    ["the date of a 13th month", learned({ date: "2026-13-45" })],
    ["the date no day", learned({ date: "28 November 2026" })],
    ["the date a time", learned({ date: "2026-11-28T00:00:00Z" })],
    ["the units no text", learned({ units: 1 })],
    ["the caveats no list", learned({ caveats: "Synthetic data." })],
    ["a caveat no text", learned({ caveats: ["Synthetic data.", 2] })],
    ["the values no record", learned({ values: [] })],
    ...["engages", "gives_secret", "searched"].flatMap((k) => [
      [`the column ${k} missing`, learned({ values: without(MODEL.learned.values, k) })],
      [`the column ${k} no record`, values({ [k]: 1 })],
      [`a value of ${k} a text`, values({ [k]: { ...MODEL.learned.values[k], opened: "3" } })],
      [`a table of ${k} holding a text`, values({ [k]: { ...MODEL.learned.values[k], tier_severity: { 1: "1" } } })],
    ]),
  ])("%s: no proper answer", async (_, body) => {
    const { read } = await modelRead(body);
    await expect(read).rejects.toThrow(NOT_PROPER);
  });
});
