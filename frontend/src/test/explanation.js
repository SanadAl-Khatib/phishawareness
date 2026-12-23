// How a score is calculated - the answers of the backend's explanation reads (Phase 9c, CC-a: C4 and C5), as
// backend/app/api/explain_schemas.py writes them, for the console's tests. Area C's own test module (2.3:
// test/server.js is nobody's to edit).
// - A person's explanation (GET .../dashboard/employees/{id}/explanation, PersonExplanationOut): EXPLAINED, one
//   person with four campaigns - every cap, both report rules and a breached step - its figures worked out by hand
//   from the engine's rules (engine.score_campaign, engine.weigh; constants.py's points and weights; the blend at
//   alpha 0.5).
// - The scoring model (GET .../scoring/model, ScoringModelOut): MODEL, today's constants by their names in
//   constants.py, the organisation's mode and alpha, and the study's learned values by column.
// - A run's explanation (GET .../sim/runs/{id}/explanation, RunExplanationOut): RUN_SCORES, the three people of
//   test/simRuns.js's run, worked out by hand; `explainedRun(run, people)`; `calculated(run, people)`: the answers of
//   the two reads a sent run's calculation makes - for every test that opens a sent run.
// - Every test that opens a person's drawer answers its explanation read (the fake server fails a test on any request
//   it has no route for): NO_EXPLANATION answers it with an error status, so the drawer draws only its one line for it
//   and its 9b parts as before - what the drawer's own tests of 9b and both axe tests need (A1: the new parts are
//   Phase 10's to check).
export const EXPLANATION_READ = (tid, eid) => `GET /api/v1/tenants/${tid}/dashboard/employees/${eid}/explanation`;
export const MODEL_READ = (tid) => `GET /api/v1/tenants/${tid}/scoring/model`;
export const NOT_EXPLAINED = "not in this test";
export const NO_EXPLANATION = { status: 500, body: { detail: NOT_EXPLAINED } };
// the error status for the people `ids` of the organisation `tid` - a route table to spread into a fake server's
export const noExplanation = (tid, ...ids) => Object.fromEntries(ids.map((id) => [EXPLANATION_READ(tid, id),
  NO_EXPLANATION]));

export const RUN_EXPLANATION_READ = (id = "r1", tid = "t1") => `GET /api/v1/tenants/${tid}/sim/runs/${id}/explanation`;

const step = (stage, points, words) => ({ stage, points, words });
const cap = (what, limit, before) => ({ what, limit, before });
const DWELL = "dwelled >10s on the landing page";

// the four campaigns, as the person API orders them: the highest r first (N3253)
// - c3 "Year-end bonus", Tier 3, 90 days old: every step - 2 + 15 + 5 + 5 + 30 + 15, the chatbot's 5 turns 40 capped
//   at 30, + 15 = 117, capped at 100 = CD 100; x 1.6 = r 160, added up as 100; w = 0.5^(90/180) = 0.7071...
// - c1 "Invoice lure", Tier 2, 180 days old: 15 + 5 + 5 + 30 and the breached step's 0 = CD 55; x 1.3 = r 71.5;
//   w = 0.5, r x w = 35.75 (the gate's worked example, GATE1_PHASE9C.md 3.7 (5))
// - c2 "Helpdesk chat", Tier 3, today: 2 + 15, the chatbot's 6 turns 48 capped at 30, + 15 = 62; reported after
//   engaging: x 0.4 = CD 24.8; x 1.6 = r 39.68; w = 1
// - c4 "Parcel notice", Tier 1, 30 days old: opened 2; reported without engaging: CD 0, r -10 (the protective
//   credit); w = 0.5^(30/180) = 0.8909...
const W90 = 0.7071067811865476;
const W30 = 0.8908987181403393;
const SUM_W = W90 + 0.5 + 1 + W30;                         // 3.098...: above the evidence floor of 1
const RW = { c3: 100 * W90, c1: 35.75, c2: 39.68, c4: -10 * W30 };
const AVERAGE = (RW.c3 + RW.c1 + RW.c2 + RW.c4) / SUM_W;   // 137.23 / 3.098 = 44.2968...
export const CAMPAIGNS = [
  { campaign_id: "c3", campaign_name: "Year-end bonus", effective_tier: 3, vector: "credential_harvest",
    steps: [step("opened", 2, "opened the email"), step("clicked", 15, "clicked the link"),
      step("dwell_over_threshold", 5, DWELL), step("field_focus", 5, "focused a credential field"),
      step("submitted", 30, "submitted the fake form"), step("download", 15, "opened/downloaded the lure attachment"),
      step("chatbot_turn", 30, "engaged the chatbot for 5 turn(s)"),
      step("chatbot_disclosure", 15, "disclosed a secret/OTP to the chatbot")],
    cap: 100, caps: [cap("chatbot_turn", 30, 40), cap("depth", 100, 117), cap("risk", 100, 160)], report_rule: null,
    cd: 100, tier_weight_hrs: 1.6, tier_weight_si: 1.0, r: 160, age_days: 90, w: W90, rw: RW.c3,
    share: RW.c3 / SUM_W },
  { campaign_id: "c1", campaign_name: "Invoice lure", effective_tier: 2, vector: "credential_harvest",
    steps: [step("clicked", 15, "clicked the link"), step("dwell_over_threshold", 5, DWELL),
      step("field_focus", 5, "focused a credential field"), step("submitted", 30, "submitted the fake form"),
      step("breached", 0, "submitted password was found in a breach corpus")],
    cap: null, caps: [], report_rule: null, cd: 55, tier_weight_hrs: 1.3, tier_weight_si: 1.2, r: 71.5,
    age_days: 180, w: 0.5, rw: RW.c1, share: RW.c1 / SUM_W },
  { campaign_id: "c2", campaign_name: "Helpdesk chat", effective_tier: 3, vector: "chatbot",
    steps: [step("opened", 2, "opened the email"), step("clicked", 15, "clicked the link"),
      step("chatbot_turn", 30, "engaged the chatbot for 6 turn(s)"),
      step("chatbot_disclosure", 15, "disclosed a secret/OTP to the chatbot")],
    cap: null, caps: [cap("chatbot_turn", 30, 48)], report_rule: "partial_credit", cd: 24.8, tier_weight_hrs: 1.6,
    tier_weight_si: 1.0, r: 39.68, age_days: 0, w: 1, rw: RW.c2, share: RW.c2 / SUM_W },
  { campaign_id: "c4", campaign_name: "Parcel notice", effective_tier: 1, vector: "link_only",
    steps: [step("opened", 2, "opened the email")], cap: null, caps: [], report_rule: "protective", cd: 0,
    tier_weight_hrs: 1.0, tier_weight_si: 1.4, r: -10, age_days: 30, w: W30, rw: RW.c4, share: RW.c4 / SUM_W },
  // the Susceptibility Index's r - CD x its own tier weight, 0 for a protective report - and its residual (N3562)
].map((c, i) => ({ ...c, r_si: [100, 66, 24.8, 0][i], rw_si: [100 * W90, 33, 24.8, 0][i] }));
// the person: the average 44.30, the peak 70.71 (c3), the blend 0.5 x 70.71 + 0.5 x 44.30 = 57.50 - HRS 57.5, High
// (50 up to 75); the Susceptibility Index (100 x 0.7071 + 66 x 0.5 + 24.8 + 0) / 3.098 = 41.5; Staff: org-risk 57.5
export const EXPLAINED = {
  employee_id: "e1", live_at: "2026-12-20T09:30:00Z", as_of_days: 0, scores_as_of: "2026-12-19T22:00:00Z", campaigns: CAMPAIGNS,
  sum_w: SUM_W, evidence_floor: 1.0, average: AVERAGE, peak: RW.c3, peak_campaign_id: "c3", mode: "blend",
  alpha: 0.5, blend: 0.5 * RW.c3 + 0.5 * AVERAGE, risk_floor: null, hrs: 57.5, band: "High", band_low: 50,
  band_high: 75, si: 41.5, org_risk: 57.5, ignored: [], ignored_after_days: 7, sum_w_si: SUM_W,
};
export const explained = (extra = {}) => ({ ...EXPLAINED, ...extra });
// The same person with two campaigns they were only sent (D1), the latest sent first: "Rota change", 3 days ago, waits;
// "Parcel pickup", 12 days ago, counts as a 0 of weight 0.5^(12/180) = 0.9548 in the index's own weights: 128.51 /
// (3.098 + 0.9548) = 31.71 - the index 31.7, the HRS as before.
const W12 = 0.9548416039104165;
export const IGNORED = [
  { campaign_id: "c6", campaign_name: "Rota change", sent_at: "2026-12-17T09:30:00Z", days_since_sent: 3, counts: false,
    age_days: 3, w: 0.9885140203528962 },
  { campaign_id: "c5", campaign_name: "Parcel pickup", sent_at: "2026-12-08T09:30:00Z", days_since_sent: 12,
    counts: true, age_days: 12, w: W12 }];
export const onlySent = (extra = {}) => explained({ ignored: IGNORED, sum_w_si: SUM_W + W12, si: 31.7, ...extra });

// the scoring model as GET .../scoring/model serves it today (routes_explain.constants_now; learned.py); the page's
// own tests read constants.py and learned.py instead (ScoreCalculation.test.jsx)
export const MODEL = {
  constants: {
    CD_POINTS: { opened: 2, clicked: 15, dwell_over_threshold: 5, field_focus: 5, typed_no_submit: 10, submitted: 30,
      download: 15, chatbot_turn: 8, chatbot_disclosure: 15 },
    DWELL_THRESHOLD_SECONDS: 10, CHATBOT_TURN_CAP: 30, CD_CAP: 100, REPORTED_AFTER_CLICK_MULTIPLIER: 0.4,
    PROTECTIVE_CREDIT_R: -10.0, TIER_SEVERITY: { 1: 1.0, 2: 1.3, 3: 1.6 }, TIER_SUSCEPTIBILITY: { 1: 1.4, 2: 1.2, 3: 1.0 },
    DECAY_HALF_LIFE_DAYS: 180, IGNORED_AFTER_DAYS: 7, CAMPAIGN_RISK_CAP: 100.0, EVIDENCE_FLOOR: 1.0,
    BANDS: { Low: 0, Moderate: 25, High: 50, Critical: 75 },
    ROLE_SENSITIVITY: { Exec: 2.0, Director: 1.6, Manager: 1.3, Staff: 1.0 }, DEFAULT_ROLE_SENSITIVITY: 1.0,
  },
  mode: "blend", alpha: 0.5,
  learned: {
    source: "The team's study of the weights.", date: "2026-11-28", units: "Points of a campaign's depth.",
    caveats: ["Synthetic data.", "A fixed 730-day half-life in his regression."],
    values: {
      engages: { opened: 3.4, clicked: 15.0, tier_severity: { 1: 1.0, 2: 1.37, 3: 1.48 }, peak_share: -0.48,
        feature_half_life_days: 730 },
      gives_secret: { opened: 34.0, submitted: 30.0, tier_severity: { 1: 1.0, 2: 1.28, 3: 1.27 }, peak_share: -0.24,
        feature_half_life_days: 730 },
      searched: { opened: 10, clicked: 15, chatbot_turn_cap: 30, reported_after_engaging: 0.7,
        tier_severity: { 1: 1.4, 2: 1.3, 3: 1.0 }, peak_share: 0, half_life_days: 2000 },
    },
  },
};

// A Tier 2 run, scored minutes after its send (w = 1), the blend at alpha 0.5:
// - e1 (Ana) had one campaign, r 28.6, 90 days old: 28.6 x 0.7071 = 20.22, alone the average and the peak: HRS 20.2.
//   She opened, clicked, stayed, focused a field and sent the form: CD 57 x 1.3 = r 74.1. Now the average (20.22 +
//   74.1) / 1.7071 = 55.25 and the peak 74.1: HRS 64.7.
// - e2 (Ben) had one, r 55, 30 days old: 55 x 0.8909 = 49.0, HRS 49.0. He opened it and reported it: r -10. Now the
//   average (49.0 - 10) / 1.8909 = 20.62 and the peak 49.0: HRS 34.8.
// - e3 (Cy) had none: HRS 0. He opened, clicked and reported: CD 17 x 0.4 = 6.8, x 1.3 = r 8.84: HRS 8.8.
// Each with the run's own score of them, as a Recompute stores it: the tier it is weighed by now, the depth, r and the
// report rule (N3332). The portal's floor lifts none of them (`risk_floor`: a number only when it holds the HRS now).
const scored = (employee_id, before, band_before, now, band_now, run_share, own) => ({ employee_id, hrs_before: before,
  band_before, hrs_now: now, band_now, hrs_without_run: before, run_share, risk_floor: null, ...own });
export const RUN_SCORES = [
  scored("e1", 20.2, "Low", 64.7, "High", 44.5, { tier: 2, cd: 57, r: 74.1, report_rule: null }),
  scored("e2", 49, "Moderate", 34.8, "Moderate", -14.2, { tier: 2, cd: 0, r: -10, report_rule: "protective" }),
  scored("e3", 0, "Low", 8.8, "Low", 8.8, { tier: 2, cd: 6.8, r: 8.84, report_rule: "partial_credit" })];
export const explainedRun = (run, people = RUN_SCORES) => ({ run_id: run.id, started_at: run.sent_at, people });
export const calculated = (run, people) => ({ [MODEL_READ("t1")]: { body: MODEL },
  [RUN_EXPLANATION_READ(run.id)]: { body: explainedRun(run, people) } });

// The what-if (C7; N3563): the same person 0, 30, 90, 180 and 365 days ahead with no new event - two Tier 1 campaigns of
// today, r 15 and 20 (the backend's own test works it out by hand, test_person_explanation.py): the weights' sum 2 x
// 0.5^(days/180); the average 17.5 while it is 1 or more, then 35 x 0.2452 = 8.58; the peak 20 x the weight; the blend; the
// Susceptibility Index (21 + 28) / 2 = 24.5, then 49 x 0.2452 = 12.0.
const two = (as_of_days, sum_w, average, peak, blend, hrs, si) => ({ ...EXPLAINED, as_of_days, sum_w, sum_w_si: sum_w,
  average, peak, blend, hrs, si, band: "Low", band_low: 0, band_high: 25, org_risk: hrs });
export const AHEAD = [two(0, 2, 17.5, 20, 18.75, 18.8, 24.5), two(30, 1.7818, 17.5, 17.818, 17.659, 17.7, 24.5),
  two(90, 1.41421, 17.5, 14.1421, 15.821, 15.8, 24.5), two(180, 1, 17.5, 10, 13.75, 13.8, 24.5),
  two(365, 0.49049, 8.5836, 4.9049, 6.744, 6.7, 12)];
// the read's answer by the days it is asked for - each person of AHEAD changed by `change` (their days' index)
export const ahead = (change = () => ({})) => (request) => {
  const days = Number(request.query.get("as_of_days") || 0);
  const i = AHEAD.findIndex((x) => x.as_of_days === days);
  return { body: { ...AHEAD[i], ...change(i) } };
};
