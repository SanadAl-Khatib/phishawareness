// What one person's events of a run come to (Phase 9c, C6; decision 29 (1)) - no component, no request: their line of
// the live trace (trace.js, in its own words) with the points each signal added, and the depth x the tier's weight = r,
// the risk of this campaign. The points and the weights are the server's constants (explainApi.getScoringModel); the
// rules are engine.score_campaign's, held to it by the test; the depth is the server's own figure and never this sum:
// steps that do not come to it are not drawn as its sum. Neither of the engine's caps can be reached in a local run.
import { figure } from "../ScoreExplanation.jsx";
import { engaged, signals } from "./trace.js";

// each signal's step of the depth (constants.py CD_POINTS' keys)
const STAGE = { opened: "opened", clicked: "clicked", stay: "dwell_over_threshold", focus: "field_focus",
  typed: "typed_no_submit", submitted: "submitted" };
export const PROTECTIVE = "protective";                    // the report rules (engine.PROTECTIVE, PARTIAL_CREDIT)
export const PARTIAL = "partial_credit";

// what a signal that came gave: {points, gave, note} - `gave`: in the points' column; `note`: why, when it adds nothing
function given(s, p, c, rule) {
  if (s.key === "sent") return { points: 0, gave: "0", note: "being sent it adds nothing" };
  if (s.key === "reported") {
    return { points: 0, gave: rule === PARTIAL ? `x ${figure(c.REPORTED_AFTER_CLICK_MULTIPLIER)}` : "to 0", note: s.note };
  }
  if (s.key === "stay" && p.longest_stay_s <= c.DWELL_THRESHOLD_SECONDS) {
    return { points: 0, gave: "0", note: `scores above ${figure(c.DWELL_THRESHOLD_SECONDS)} s` };
  }
  if (s.key === "typed" && p.submitted_at) {
    return { points: 0, gave: "0", note: "the form was sent instead" };
  }
  const points = c.CD_POINTS[STAGE[s.key]];
  return { points, gave: `+${figure(points)}`, note: "" };
}

// {steps, sum, depth, weight, risk, rule, onlySent} - `steps`: the trace's signals, each that came with what it gave;
// `sum`: how the depth adds up, "" when it is no sum; `c`: the scoring model's constants
export function workedOut(vector, p, tier, c) {
  const rule = !p.reported_at ? null : engaged(p) ? PARTIAL : PROTECTIVE;
  const steps = signals(vector, p).map((s) => ({ ...s, ...(s.reached ? given(s, p, c, rule) : { points: 0, gave: "" }) }));
  const points = steps.map((s) => s.points).filter(Boolean);
  const added = points.reduce((total, n) => total + n, 0);
  const times = rule === PARTIAL ? c.REPORTED_AFTER_CLICK_MULTIPLIER : 1;
  const depth = p.compromise_depth;
  const adds = points.length > 0 && Math.abs(added * times - depth) < 0.005;     // a protective report's depth is 0
  const all = points.map((n) => figure(n)).join(" + ");
  const weight = c.TIER_SEVERITY[tier];
  return { steps, depth, weight, rule, sum: !adds ? "" : rule ? `(${all}) x ${figure(times)}` : all,
           risk: rule === PROTECTIVE ? c.PROTECTIVE_CREDIT_R : depth * weight,
           onlySent: !engaged(p) && !p.opened_at && !p.reported_at };
}
