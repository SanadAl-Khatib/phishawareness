// How a score is calculated - the console's reads of it (Phase 9c, area C: C4 and C5 - PLAN_PHASE9C_BUILD.md
// section 8; decisions 29-31). Area C's own module (2.3: api.js is S4's): built from api.js's exported helpers, each
// answer held to the shape the backend gives (backend/app/api/explain_schemas.py, routes_explain.py) and to what the
// drawer and the page draw from it - an answer of another shape is a failed read with the console's own sentence
// ("The server did not answer properly (200) ..."), never a drawer or a page that cannot be drawn (K2's rule).
// Every answer the backend gives passes; what neither draws (another constant, another learned value) passes too
// (N3255).
// - A person's explanation (the drawer, C4): live now, step by step - each campaign's steps, caps (N3253: every cap in
//   the order applied - "chatbot_turn", "depth", then "risk" / "risk_si"), report rule, tier and decay; the person's
//   average, peak, blend, floor and band; and the Susceptibility Index's side - each campaign's residual in it and the
//   campaigns they were only sent (N3562). Held to the person asked for (N3256).
// - A run's explanation (the run's view, C6): each of its people who has not left - the HRS and band before the run,
//   the same now, and now without it; and the run's own score of them, as a Recompute stores it (N3332): the tier they
//   are scored on now, the depth, r and the report rule; and the portal's floor, when it holds the HRS now (N3654).
//   Held to the run asked for. Polled with the live trace
//   (simulations/useRunPoll.js): the server counts no poll as activity.
// - The scoring model (the page, C5; the run's view, C6): today's constants by their names in constants.py (BANDS as
//   each band's lower bound - N3350), the organisation's mode and alpha, and the study's learned values by column
//   (N3351).
import { aBool, aDay, aNumber, aRecord, aText, aTime, asShaped, listOf, noneOr, numbers, req } from "./api.js";

const t = (tid) => `/api/v1/tenants/${tid}`;
const BANDS = ["Low", "Moderate", "High", "Critical"];
const MODES = ["average", "peak", "blend"];
// the report rules the engine applies (engine.PROTECTIVE, engine.PARTIAL_CREDIT) - or none
const RULES = ["protective", "partial_credit"];
const every = (o, keys, shaped) => keys.every((k) => shaped(o[k]));

// --- a person's explanation (GET .../dashboard/employees/{id}/explanation, PersonExplanationOut) ---
const stepShaped = (s) => aText(s.stage) && aNumber(s.points) && aText(s.words);
const capShaped = (c) => aText(c.what) && numbers(c, ["limit", "before"]);
const campaignShaped = (c) => ["campaign_id", "campaign_name", "vector"].every((k) => aText(c[k]))
  && Number.isInteger(c.effective_tier) && listOf(stepShaped)(c.steps) && noneOr(c.cap, aNumber)
  && listOf(capShaped)(c.caps) && noneOr(c.report_rule, (r) => RULES.includes(r))
  && numbers(c, ["cd", "tier_weight_hrs", "tier_weight_si", "r", "age_days", "w", "rw", "share", "rw_si"]);
const ignoredShaped = (i) => aText(i.campaign_id) && aText(i.campaign_name) && aBool(i.counts)
  && numbers(i, ["days_since_sent", "age_days", "w"]);
// (its `employee_id` is held to the person asked for, below - a text of itself)
const explanationShaped = (x) => aRecord(x) && aTime(x.live_at)
  && noneOr(x.scores_as_of, aTime) && listOf(campaignShaped)(x.campaigns) && listOf(ignoredShaped)(x.ignored)
  && numbers(x, ["sum_w", "evidence_floor", "average", "peak", "alpha", "blend", "hrs", "band_low", "band_high", "si",
                 "org_risk", "ignored_after_days", "sum_w_si"])
  // the peak's campaign is one of them: the drawer names it
  && noneOr(x.peak_campaign_id, (id) => aText(id) && x.campaigns.some((c) => c.campaign_id === id))
  && MODES.includes(x.mode) && noneOr(x.risk_floor, aNumber) && BANDS.includes(x.band);
// `days`: as of that many days ahead with no new event (the what-if, C7) - one of WHAT_IF_DAYS, which routes_explain.py
// has too (0: as of now). The answer is held to the days asked for: today's score is never drawn as one of then (N3563).
export const WHAT_IF_DAYS = [0, 30, 90, 180, 365];
export const getExplanation = async (tid, eid, days = 0) => asShaped(
  await req(`${t(tid)}/dashboard/employees/${eid}/explanation${days ? `?as_of_days=${days}` : ""}`),
  (x) => explanationShaped(x) && x.employee_id === eid && x.as_of_days === days);

// --- a run's explanation (GET .../sim/runs/{id}/explanation, RunExplanationOut) ---
const isNone = (v) => v === null || v === undefined;
const personScored = (p) => aText(p.employee_id)
  && numbers(p, ["hrs_now", "hrs_without_run", "run_share", "cd", "r"]) && BANDS.includes(p.band_now)
  && [1, 2, 3].includes(p.tier) && noneOr(p.report_rule, (rule) => RULES.includes(rule)) && noneOr(p.risk_floor, aNumber)
  // before the run: a score with its band, or neither (a run not sent yet)
  && (isNone(p.hrs_before) ? isNone(p.band_before) : aNumber(p.hrs_before) && BANDS.includes(p.band_before));
const runExplained = (x) => aRecord(x) && noneOr(x.started_at, aTime) && listOf(personScored)(x.people);
export const getRunExplanation = async (tid, id) => asShaped(
  await req(`${t(tid)}/sim/runs/${id}/explanation`), (x) => runExplained(x) && x.run_id === id);

// --- the scoring model (GET .../scoring/model, ScoringModelOut) ---
const aTable = (v) => aRecord(v) && Object.values(v).every(aNumber);
const aWeight = (v) => aNumber(v) || aTable(v);
// what the page draws: these numbers, these tables with these keys
const SCALARS = ["DWELL_THRESHOLD_SECONDS", "CHATBOT_TURN_CAP", "CD_CAP", "REPORTED_AFTER_CLICK_MULTIPLIER",
  "PROTECTIVE_CREDIT_R", "DECAY_HALF_LIFE_DAYS", "IGNORED_AFTER_DAYS", "CAMPAIGN_RISK_CAP", "EVIDENCE_FLOOR",
  "DEFAULT_ROLE_SENSITIVITY"];
export const STAGES = ["opened", "clicked", "dwell_over_threshold", "field_focus", "typed_no_submit", "submitted",
  "download", "chatbot_turn", "chatbot_disclosure"];
const TIERS = ["1", "2", "3"];
const COLUMNS = ["engages", "gives_secret", "searched"];
const constantsShaped = (c) => aRecord(c) && Object.values(c).every(aWeight) && every(c, SCALARS, aNumber)
  && every(c, ["CD_POINTS", "TIER_SEVERITY", "TIER_SUSCEPTIBILITY", "BANDS", "ROLE_SENSITIVITY"], aTable)
  && every(c.CD_POINTS, STAGES, aNumber) && every(c.TIER_SEVERITY, TIERS, aNumber)
  && every(c.TIER_SUSCEPTIBILITY, TIERS, aNumber) && every(c.BANDS, BANDS, aNumber);
const learnedShaped = (l) => aRecord(l) && aText(l.source) && aDay(l.date) && aText(l.units)
  && Array.isArray(l.caveats) && l.caveats.every(aText)
  && aRecord(l.values) && every(l.values, COLUMNS, (column) => aRecord(column) && Object.values(column).every(aWeight));
const modelShaped = (m) => aRecord(m) && constantsShaped(m.constants) && MODES.includes(m.mode) && aNumber(m.alpha)
  && learnedShaped(m.learned);
export const getScoringModel = async (tid) => asShaped(await req(`${t(tid)}/scoring/model`), modelShaped);
