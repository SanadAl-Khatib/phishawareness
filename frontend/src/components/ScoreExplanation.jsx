import React from "react";
import { localDateTime } from "../time.js";
import { BandChip } from "./shared.jsx";

// How a person's score adds up, live now (Phase 9c, C4 - PLAN_PHASE9C_BUILD.md section 8; decisions 29 (1), 31 (1)):
// the person's explanation as the server worked it out with the engine's own functions (explainApi.getExplanation),
// drawn as it is - the drawer adds up only what it shows (the steps' points, the residuals) and computes no part of
// the formula (N3257). For each campaign, in the person API's order: its steps with their points - the chatbot's
// turns' cap after their step -, the steps' sum and the depth's cap, the report rule, CD x the tier's weight = r and
// r's caps as it is added up, x its decay weight = today's residual, and its part of the average; with the effective
// tier and the concrete vector it was scored on. Then the person's average, peak and blend, the mode the organisation
// scores by, the portal's floor when it lifts the score, the HRS in its band, the Susceptibility Index and the
// organisation risk; "live now" beside the stored scores' "as of"; and the link to "How this score is calculated"
// (`onCalculation`, when given). Built from the drawer's own parts (A1: its accessibility is Phase 10's).

// a figure as the explanation gives it, to at most `places` decimals and no trailing zero: 35.75, 0.5, 160, -10 (and
// never "-0": String(-0) is "0")
export const figure = (value, places = 2) => String(Number(value.toFixed(places)));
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

function Campaign({ c }) {
  const caps = (what) => c.caps.filter((cap) => cap.what === what);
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
      <Line words={`x weight ${figure(c.w, 3)} (${days(c.age_days)} old)`} value={`= ${figure(c.rw)} today`} />
      <Line words="its part of the average" value={figure(c.share)} />
    </div>
  );
}

export default function ScoreExplanation({ explanation: x, onCalculation }) {
  const residuals = x.campaigns.reduce((total, c) => total + c.rw, 0);
  const peak = x.campaigns.find((c) => c.campaign_id === x.peak_campaign_id);
  return (
    <div>
      <h3 className="section-label">How this score adds up</h3>
      <p className="as-of">
        Live now (<time dateTime={x.live_at}>{localDateTime(x.live_at)}</time>) - {x.scores_as_of
          ? <>the scores above are as of <time dateTime={x.scores_as_of}>{localDateTime(x.scores_as_of)}</time>.</>
          : "no Recompute has stored the scores above yet."}
      </p>
      {x.campaigns.map((c) => <Campaign key={c.campaign_id} c={c} />)}
      <div className="camp-item">
        {x.campaigns.length ? (
          <>
            <Line words={`the average: ${figure(residuals)} / max(${figure(x.sum_w, 3)}, ${figure(x.evidence_floor)})`
              + (residuals < 0 ? " - below 0 counts as 0" : "")} value={`= ${figure(x.average)}`} />
            <Line words={`the peak: ${peak ? peak.campaign_name || spoken(peak.vector) : "none"}`}
                  value={`= ${figure(x.peak)}`} />
            <Line words={`the blend: ${figure(x.alpha)} x ${figure(x.peak)} + ${figure(1 - x.alpha)} x `
              + figure(x.average)} value={`= ${figure(x.blend)}`} />
          </>
        ) : <Line words="no campaign scored yet" value="0" />}
        <Line words={`scored by ${MODE[x.mode]}`} value={`HRS ${figure(x[x.mode], 1)}`} />
        {x.risk_floor !== null && x.risk_floor !== undefined && (
          <Line words="the remediation portal's baseline floor holds it at" value={`HRS ${figure(x.risk_floor, 1)}`} />
        )}
        <div className="ladder-caption">
          <span>HRS {figure(x.hrs, 1)} <BandChip band={x.band} /></span>
          <span className="mono dim">from {figure(x.band_low)} up to {figure(x.band_high)}</span>
        </div>
        <Line words={`the Susceptibility Index ${figure(x.si, 1)}`} value={`org-risk ${figure(x.org_risk, 1)}`} />
      </div>
      {onCalculation && (
        <button type="button" className="link-btn" onClick={onCalculation}>How this score is calculated</button>
      )}
    </div>
  );
}
