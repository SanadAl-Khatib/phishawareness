// How a score is calculated - the console's reads of it (Phase 9c, area C: C4 and C5 - PLAN_PHASE9C_BUILD.md
// section 8; decisions 29-31). Area C's own module (2.3: api.js is S4's): built from api.js's exported helpers, each
// answer held to the shape the backend gives (backend/app/api/explain_schemas.py, routes_explain.py) and to what the
// drawer and the page draw from it - an answer of another shape is a failed read with the console's own sentence
// ("The server did not answer properly (200) ..."), never a drawer or a page that cannot be drawn (K2's rule).
// Every answer the backend gives passes; what neither draws (another constant, another learned value) passes too
// (N3255).
// - A person's explanation (the drawer, C4): live now, step by step - each campaign's steps, caps (N3253: every cap in
//   the order applied - "chatbot_turn", "depth", then "risk" / "risk_si"), report rule, tier and decay; the person's
//   average, peak, blend, floor and band. Held to the person asked for (N3256).
// - The scoring model (the page, C5): today's constants by their names in constants.py (BANDS as each band's lower
//   bound - N3350), the organisation's mode and alpha, and the study's learned values by column (N3351).
import { aNumber, aRecord, aText, aTime, asShaped, listOf, noneOr, numbers, req } from "./api.js";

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
  && numbers(c, ["cd", "tier_weight_hrs", "tier_weight_si", "r", "age_days", "w", "rw", "share"]);
// (its `employee_id` is held to the person asked for, below - a text of itself)
const explanationShaped = (x) => aRecord(x) && aTime(x.live_at)
  && noneOr(x.scores_as_of, aTime) && listOf(campaignShaped)(x.campaigns)
  && numbers(x, ["sum_w", "evidence_floor", "average", "peak", "alpha", "blend", "hrs", "band_low", "band_high", "si",
                 "org_risk"])
  // the peak's campaign is one of them: the drawer names it
  && noneOr(x.peak_campaign_id, (id) => aText(id) && x.campaigns.some((c) => c.campaign_id === id))
  && MODES.includes(x.mode) && noneOr(x.risk_floor, aNumber) && BANDS.includes(x.band);
export const getExplanation = async (tid, eid) => asShaped(
  await req(`${t(tid)}/dashboard/employees/${eid}/explanation`), (x) => explanationShaped(x) && x.employee_id === eid);

// --- the scoring model (GET .../scoring/model, ScoringModelOut) ---
const aTable = (v) => aRecord(v) && Object.values(v).every(aNumber);
const aWeight = (v) => aNumber(v) || aTable(v);
const aDay = (v) => aText(v) && /^\d{4}-\d{2}-\d{2}$/.test(v);
// what the page draws: these numbers, these tables with these keys
const SCALARS = ["DWELL_THRESHOLD_SECONDS", "CHATBOT_TURN_CAP", "CD_CAP", "REPORTED_AFTER_CLICK_MULTIPLIER",
  "PROTECTIVE_CREDIT_R", "DECAY_HALF_LIFE_DAYS", "CAMPAIGN_RISK_CAP", "EVIDENCE_FLOOR", "DEFAULT_ROLE_SENSITIVITY"];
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
