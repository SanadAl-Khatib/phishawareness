import React from "react";
import { asWeight, blendOf, figure, overWeights, partsOf, weightFor, withoutRounding } from "../figures.js";
import { localDateTime } from "../time.js";
import { BandChip } from "./shared.jsx";

// How a person's score adds up, live now (Phase 9c, C4 - PLAN_PHASE9C_BUILD.md section 8; decisions 29 (1), 31
// (1)): the person's explanation as the server worked it out with the engine's own functions
// (explainApi.getExplanation), drawn as it is - the drawer adds up only what it shows (the steps' points, the
// residuals) and computes no part of the formula (N3257). For each campaign, in the person API's order: its steps
// with their points - the chatbot's turns' cap after their step -, the steps' sum and the depth's cap, the report
// rule, CD x the tier's weight = r and r's caps as it is added up, x its decay weight = today's residual, and its
// part of the average; with the effective tier and the concrete vector it was scored on. Then each campaign the
// person was only sent: no part of the HRS, and from some days after its send a 0 in the Susceptibility Index's own
// weights (D1; N3562). Then the person's average, peak and blend, the mode the organisation scores by, the portal's
// floor when it lifts the score, the HRS in its band, the Susceptibility Index and the organisation risk; "live
// now" beside the stored scores' "as of"; and the link to "How this score is calculated" (`onCalculation`, when
// given). Built from the drawer's own parts (A1: its accessibility is Phase 10's).
// Each line comes out as it is written, worked out by hand: its figures have the decimals that takes (figures.js, N3662).
// (The average's sum is of the residuals before they are rounded: added up as written, they may be 0.01 a campaign off.)

const spoken = (name) => name.replace(/_/g, " ");
const days = (age) => {
  const n = Math.round(age);
  return `${n} ${n === 1 ? "day" : "days"}`;
};
const MODE = { average: "the average", peak: "the peak", blend: "the blend" };
// what each cap holds back (engine.Cap's `what`); another the server may add later is named by its own words
const CAPPED = { chatbot_turn: "the chatbot's turns", depth: "the depth", risk: "r as it is added up",
  risk_si: "the Susceptibility Index's r as it is added up" };
const AFTER_R = ["chatbot_turn", "depth"];
// what holds an HRS the portal's floor lifted - a run's calculation says it too (simulations/RunCalculation.jsx)
export const FLOOR_HOLDS = "remediation portal's baseline floor holds it at";

function Line({ words, value }) {
  return (
    <div className="ladder-caption">
      <span className="faint">{words}</span>
      <span className="mono dim">{value}</span>
    </div>
  );
}
const capLines = (caps) => caps.map((cap, i) => (
  <Line key={`${cap.what}-${i}`} words={`${CAPPED[cap.what] || spoken(cap.what)}: at most ${figure(cap.limit)}`}
        value={`was ${figure(cap.before)}`} />
));

function Campaign({ c, share }) {
  const caps = (what) => c.caps.filter((cap) => cap.what === what);
  const [held] = caps("risk");                             // r as it is added up
  const sum = c.steps.reduce((total, step) => total + step.points, 0);
  return (
    <div className="camp-item">
      <div className="row1">
        <span className="t">{c.campaign_name || spoken(c.vector)}</span>
        <span className="risk-num">Tier {c.effective_tier} - {spoken(c.vector)}</span>
      </div>
      {c.steps.map((step, i) => (
        <React.Fragment key={i}>
          <Line words={step.words} value={`+${figure(step.points)}`} />
          {step.stage === "chatbot_turn" && capLines(caps("chatbot_turn"))}
        </React.Fragment>
      ))}
      <Line words="the steps" value={`= ${figure(sum)}`} />
      {capLines(caps("depth"))}
      {c.report_rule === "partial_credit" && (
        <Line words="reported after engaging: partial credit" value={`CD ${figure(c.cd)}`} />
      )}
      {c.report_rule === "protective"
        ? <Line words="reported without engaging: the protective credit" value={`CD ${figure(c.cd)}, r ${figure(c.r)}`} />
        : <Line words={`CD ${figure(c.cd)} x Tier ${c.effective_tier}'s weight ${figure(c.tier_weight_hrs)}`}
                value={`= r ${figure(c.r)}`} />}
      {capLines(c.caps.filter((cap) => !AFTER_R.includes(cap.what)))}
      <Line words={`x weight ${weightFor(held ? held.limit : c.r, c.w, c.rw)} (${days(c.age_days)} old)`}
            value={`= ${figure(c.rw)} today`} />
      <Line words="its part of the average" value={share} />
    </div>
  );
}

// A campaign the person was only sent (its wait in whole days gone by: 6.9 is 6, not yet 7)
function OnlySent({ c, after }) {
  return (
    <div className="camp-item">
      <div className="row1">
        <span className="t">{c.campaign_name || "a campaign with no name"}</span>
        <span className="risk-num">only sent</span>
      </div>
      <Line words="sent, and nothing done with it" value="not in the HRS" />
      {c.counts ? (
        <Line words={`in the Susceptibility Index: a 0 of weight ${asWeight(c.w)} (${days(c.age_days)} old)`} value="= 0" />
      ) : (
        <Line words={`in the Susceptibility Index from ${days(after)} after its send, ${Math.floor(c.days_since_sent)} so far`}
              value="not yet" />
      )}
    </div>
  );
}

// how the Susceptibility Index adds up: the campaigns' residuals in it over its own weights, those only sent among them
function indexWords(x) {
  if (!x.campaigns.length) return "the Susceptibility Index";
  const counted = x.ignored.filter((c) => c.counts).length;
  const [residuals, weights] = overWeights(x.campaigns.reduce((total, c) => total + c.rw_si, 0), x.sum_w_si,
                                           x.evidence_floor, x.si, 1);
  return `the Susceptibility Index: ${residuals} / max(${weights}, ${figure(x.evidence_floor)})`
    + (counted ? ` - with ${counted} only sent` : "");
}

export default function ScoreExplanation({ explanation: x, onCalculation }) {
  const residuals = x.campaigns.reduce((total, c) => total + c.rw, 0);
  const peak = x.campaigns.find((c) => c.campaign_id === x.peak_campaign_id);
  const shares = partsOf(x.campaigns.map((c) => c.share), x.average);
  const [sum, weights] = overWeights(residuals, x.sum_w, x.evidence_floor, x.average, 2);
  const [worst, mean] = blendOf(x.alpha, x.peak, x.average, x.blend, 2);
  const alpha = (value) => figure(value, 5);               // set in hundredths here, freely through the API
  const score = withoutRounding(x[x.mode]);
  return (
    <div>
      <h3 className="section-label">How this score adds up</h3>
      <p className="as-of">
        Live now (<time dateTime={x.live_at}>{localDateTime(x.live_at)}</time>) - {x.scores_as_of
          ? <>the scores above are as of <time dateTime={x.scores_as_of}>{localDateTime(x.scores_as_of)}</time>.</>
          : "no Recompute has stored the scores above yet."}
      </p>
      {x.campaigns.map((c, i) => <Campaign key={c.campaign_id} c={c} share={shares[i]} />)}
      {x.ignored.map((c) => <OnlySent key={c.campaign_id} c={c} after={x.ignored_after_days} />)}
      <div className="camp-item">
        {x.campaigns.length ? (
          <>
            <Line words={`the average: ${sum} / max(${weights}, ${figure(x.evidence_floor)})`
              + (residuals < 0 ? " - below 0 counts as 0" : "")} value={`= ${figure(x.average)}`} />
            <Line words={`the peak: ${peak ? peak.campaign_name || spoken(peak.vector) : "none"}`}
                  value={`= ${figure(x.peak)}`} />
            <Line words={`the blend: ${alpha(x.alpha)} x ${worst} + ${alpha(1 - x.alpha)} x ${mean}`}
                  value={`= ${figure(x.blend)}`} />
          </>
        ) : <Line words="no campaign scored yet" value="0" />}
        {/* the figure again only when its two decimals above would round to another HRS: 57.448, not 57.45 */}
        <Line words={`scored by ${MODE[x.mode]}${score === figure(x[x.mode]) ? "" : `: ${score}`}`}
              value={`HRS ${figure(x[x.mode], 1)}`} />
        {x.risk_floor !== null && x.risk_floor !== undefined && (
          <Line words={`the ${FLOOR_HOLDS}`} value={`HRS ${figure(x.risk_floor, 1)}`} />
        )}
        <div className="ladder-caption">
          <span>HRS {figure(x.hrs, 1)} <BandChip band={x.band} /></span>
          <span className="mono dim">from {figure(x.band_low)} up to {figure(x.band_high)}</span>
        </div>
        <Line words={indexWords(x)} value={`${x.campaigns.length ? "= " : ""}${figure(x.si, 1)}`} />
        <Line words="the organisation risk" value={figure(x.org_risk, 1)} />
      </div>
      {onCalculation && (
        <button type="button" className="link-btn" onClick={onCalculation}>How this score is calculated</button>
      )}
    </div>
  );
}
