import React, { useEffect, useId, useState } from "react";
import { STAGES, getScoringModel } from "../explainApi.js";
import { figure } from "../figures.js";
import ScrollBox from "./ScrollBox.jsx";
import { BandChip } from "./shared.jsx";
import { WhatIf, WhatIfHow } from "./WhatIf.jsx";

// How this score is calculated (Phase 9c, C5 - PLAN_PHASE9C_BUILD.md section 8; decisions 30 (1), 31 (1), 46 (1),
// 47 (1)): the formula written with x, today's weights read live from the server (explainApi.getScoringModel:
// constants.py's own, each by its name there - one source per number) beside the team's study - its two learned
// columns and its searched formula, with its source, units and each caveat -, the half-life of 180 days ("90 until
// Phase 9b"), the gate's worked example (GATE1_PHASE9C.md 3.7 (5)) worked out from today's constants, the bands, and
// three things the steps alone do not say: typing and sending are alternatives, a local run cannot reach the download
// and chatbot steps, and a change of the scoring model moves bands and gives "failure" modules. Its numbers are pinned
// to constants.py (ScoreCalculation.test.jsx). App gives it `settings` as it gives Trends: the person from a drawer's
// link (`settings.person`), whose score ahead is then the page's first part (C7, the what-if: WhatIf.jsx). An alpha has
// all its decimals, five at most, wherever the page writes it, as there (the last check's py-3). Built from the
// console's own parts (A1: its accessibility is Phase 10's).

// each step of the depth (constants.py CD_POINTS' keys) in words; one the server may add later, by its own name
const STEP = {
  opened: "Opened the email", clicked: "Clicked the link", field_focus: "Focused a credential field",
  typed_no_submit: "Typed into a field without sending the form", submitted: "Sent the form",
  download: "Downloaded the attachment", chatbot_turn: "A turn with the chatbot",
  chatbot_disclosure: "Told the chatbot a secret",
};
const stepWords = (stage, c) => (stage === "dwell_over_threshold" ? `Stayed on the page over ${c.DWELL_THRESHOLD_SECONDS} s`
  : STEP[stage] || stage.replace(/_/g, " "));
const MODE = { average: "the average", peak: "the peak", blend: "the blend" };
// a calendar day of the server's (YYYY-MM-DD) in the viewer's own language, read in UTC so no zone moves it
const day = (ymd) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
  .format(new Date(`${ymd}T00:00:00Z`));
// the bands by their lower bounds, lowest first (constants.py BANDS, served as each band's lower bound - N3350)
const bandsOf = (c) => Object.entries(c.BANDS).sort((a, b) => a[1] - b[1]);
// a score's band, read from it as shown (one decimal) - engine.band_for's rule, over the served bounds
function bandOf(c, score) {
  const shown = Number(score.toFixed(1));
  const bands = bandsOf(c);
  return bands.reduce((found, [name, low]) => (shown >= low ? name : found), bands[0][0]);
}

// the gate's worked example (3.7 (5)) from today's constants: click, a stay, the password field's focus and the form
// sent, on Tier 2, one half-life old; then with an open too on Tier 3, with and without a manager on file (N3260)
function workedExample(model) {
  const c = model.constants;
  const p = c.CD_POINTS;
  const parts = [p.clicked, p.dwell_over_threshold, p.field_focus, p.submitted];
  const cd = parts.reduce((total, points) => total + points, 0);
  const r = cd * c.TIER_SEVERITY["2"];
  const age = c.DECAY_HALF_LIFE_DAYS;
  const w = 0.5 ** (age / c.DECAY_HALF_LIFE_DAYS);
  const rw = Math.min(r, c.CAMPAIGN_RISK_CAP) * w;
  const average = rw / Math.max(w, c.EVIDENCE_FLOOR);
  const blend = model.alpha * rw + (1 - model.alpha) * average;
  const hrs = { average, peak: rw, blend }[model.mode];
  const opened = cd + p.opened;
  return { parts, cd, r, rSi: cd * c.TIER_SUSCEPTIBILITY["2"], age, w, rw, average, blend, hrs, opened,
    r3: opened * c.TIER_SEVERITY["3"], r3as2: opened * c.TIER_SEVERITY["2"] };
}

function Panel({ title, children }) {
  return (
    <div className="panel">
      <div className="panel-head"><h2>{title}</h2></div>
      <div className="panel-body">{children}</div>
    </div>
  );
}
const P = ({ children }) => <p className="int-intro">{children}</p>;

function Formula({ model }) {
  const c = model.constants;
  const tiers = (weights) => ["1", "2", "3"].map((k) => `Tier ${k} x${figure(weights[k])}`).join(", ");
  const roles = Object.entries(c.ROLE_SENSITIVITY).map(([role, k]) => `${role} x${figure(k)}`).join(", ");
  return (
    <Panel title="The formula">
      <P><strong>Layer 1 - the depth.</strong> <code>CD = the points of each step reached, added up</code>, at most{" "}
        {figure(c.CD_CAP)}: each step counts once - a stay only over {c.DWELL_THRESHOLD_SECONDS} s, the chatbot's
        turns {figure(c.CD_POINTS.chatbot_turn)} each and together at most {figure(c.CHATBOT_TURN_CAP)}. Each step's
        points are in the table below.</P>
      <P><strong>A report.</strong> Reported without engaging: <code>CD = 0</code> and{" "}
        <code>r = {figure(c.PROTECTIVE_CREDIT_R)}</code> for the HRS (0 for the Susceptibility Index) - the protective
        credit. Reported after engaging: <code>CD x {figure(c.REPORTED_AFTER_CLICK_MULTIPLIER)}</code> - partial
        credit.</P>
      <P><strong>Layer 2 - the tier.</strong> <code>r = CD x T</code>, T the campaign's tier weight - for the HRS{" "}
        {tiers(c.TIER_SEVERITY)}; for the Susceptibility Index {tiers(c.TIER_SUSCEPTIBILITY)}. A Tier 3 campaign is
        weighed as Tier 2 for a person with no manager on file. When it is added up, r counts at most{" "}
        {figure(c.CAMPAIGN_RISK_CAP)}.</P>
      <P><strong>Layer 3 - the decay.</strong> <code>w = 0.5^(age_days / {figure(c.DECAY_HALF_LIFE_DAYS)})</code>, and a
        campaign's residual today is <code>r x w</code>. A campaign's age counts from its date; a local run's from its
        send.{" "}
        <code>average = sum(r x w) / max(sum(w), {figure(c.EVIDENCE_FLOOR)})</code> - the evidence floor makes a lone,
        old campaign fade; <code>peak = max(r x w)</code>; <code>blend = alpha x peak + (1 - alpha) x average</code>.
        This organisation's HRS is {MODE[model.mode]}{model.mode === "blend" ? `, alpha ${figure(model.alpha, 5)}` : ""},
        from 0 to 100.</P>
      <P><strong>The Susceptibility Index</strong> is the same average over the Susceptibility Index's r:{" "}
        <code>sum(r_si x w) / max(sum(w) + w_ignored, {figure(c.EVIDENCE_FLOOR)})</code>, w_ignored the weight of each
        campaign the person was only sent, from {c.IGNORED_AFTER_DAYS} days after its send - it counts as 0 there, and
        never in the HRS. A local run completed or halted before those {c.IGNORED_AFTER_DAYS} days had passed is not
        counted: its people did not have the full time to react. <strong>The organisation risk</strong>{" "}
        is <code>HRS x role sensitivity</code> - {roles}, anyone else x{figure(c.DEFAULT_ROLE_SENSITIVITY)}.</P>
    </Panel>
  );
}

function HalfLife({ c }) {
  const h = c.DECAY_HALF_LIFE_DAYS;
  return (
    <Panel title="The half-life">
      <P>A campaign's weight halves every <strong>{figure(h)} days</strong>: w is 0.5 after {figure(h)} days and 0.25
        after {figure(2 * h)}. It was 90 days until December 2026, when the team's study of the weights led to 180
        (the table below): a score rests on more evidence, and still follows a change in a person.</P>
    </Panel>
  );
}

function Example({ model }) {
  const c = model.constants;
  const x = workedExample(model);
  const [t2, t3] = [c.TIER_SEVERITY["2"], c.TIER_SEVERITY["3"]];
  return (
    <Panel title="A worked example">
      <P>A person clicks the link, stays on the page over {c.DWELL_THRESHOLD_SECONDS} s, focuses the password field and
        sends the form: <code>CD = {x.parts.map((n) => figure(n)).join(" + ")} = {figure(x.cd)}</code>.</P>
      <P>On a Tier 2 campaign: <code>r = {figure(x.cd)} x {figure(t2)} = {figure(x.r)}</code> ({bandOf(c, x.r)}); for the
        Susceptibility Index <code>{figure(x.cd)} x {figure(c.TIER_SUSCEPTIBILITY["2"])} = {x.rSi.toFixed(1)}</code>.</P>
      <P>After {figure(x.age)} days, one half-life: <code>w = 0.5^({figure(x.age)} / {figure(c.DECAY_HALF_LIFE_DAYS)}) =
        {" "}{figure(x.w, 3)}</code>, and its residual <code>r x w = {figure(Math.min(x.r, c.CAMPAIGN_RISK_CAP))} x{" "}
        {figure(x.w, 3)} = {figure(x.rw)}</code>.</P>
      <P>Alone, it gives an average of <code>{figure(x.rw)} / max({figure(x.w, 3)}, {figure(c.EVIDENCE_FLOOR)}) ={" "}
        {figure(x.average)}</code> and a peak of {figure(x.rw)}, so the blend (alpha {figure(model.alpha, 5)}) gives{" "}
        {figure(x.blend)}. This organisation's HRS, {MODE[model.mode]}: {figure(x.hrs)}, shown as{" "}
        <strong>{x.hrs.toFixed(1)}</strong> ({bandOf(c, x.hrs)}).</P>
      <P>With an open too (+{figure(c.CD_POINTS.opened)}), CD {figure(x.opened)}. On Tier 3, for a person with a manager
        on file: <code>{figure(x.opened)} x {figure(t3)} = {figure(x.r3)}</code> ({bandOf(c, x.r3)}). Without a manager
        on file it is weighed as Tier 2: <code>{figure(x.opened)} x {figure(t2)} = {figure(x.r3as2)}</code>{" "}
        ({bandOf(c, x.r3as2)}).</P>
    </Panel>
  );
}

function Bands({ c }) {
  const bands = bandsOf(c);
  return (
    <Panel title="The bands">
      <P>A score's band is read from it as shown, to one decimal: {figure(bands[1][1] - 0.1, 1)} is {bands[0][0]},{" "}
        {bands[1][1].toFixed(1)} is {bands[1][0]}.</P>
      <div>
        {bands.map(([name, low], i) => (
          <div className="ladder-caption" key={name}>
            <BandChip band={name} />
            <span className="mono dim">from {figure(low)} up to {i + 1 < bands.length ? figure(bands[i + 1][1]) : 100}</span>
          </div>
        ))}
      </div>
    </Panel>
  );
}

// a cell of the table: a number as served ("x" before a multiplier, a note after; to two decimals unless told), or "-"
// where a column has none
const cell = (v, { times = false, note = "", places = 2 } = {}) => (typeof v === "number"
  ? `${times ? "x" : ""}${figure(v, places)}${note}` : "-");
function weightRows(model) {
  const c = model.constants;
  const { engages, gives_secret: secret, searched } = model.learned.values;
  const tierOf = (column, k) => {
    const table = column.tier_severity;
    return table && typeof table === "object" ? table[k] : undefined;
  };
  const share = { average: 0, peak: 1, blend: model.alpha }[model.mode];
  return [
    ...STAGES.map((k) => [stepWords(k, c), cell(c.CD_POINTS[k]), cell(engages[k]), cell(secret[k]), cell(searched[k])]),
    ["The chatbot's turns together, at most", cell(c.CHATBOT_TURN_CAP), "-", "-", cell(searched.chatbot_turn_cap)],
    ["A report without engaging (r)", cell(c.PROTECTIVE_CREDIT_R), cell(engages.reported_without_engaging),
      cell(secret.reported_without_engaging), cell(searched.reported_without_engaging)],
    ["A report after engaging (the depth multiplied)", cell(c.REPORTED_AFTER_CLICK_MULTIPLIER, { times: true }), "-", "-",
      cell(searched.reported_after_engaging, { times: true })],
    ["A report after engaging (points, his model)", "-", cell(engages.reported_after_engaging_points),
      cell(secret.reported_after_engaging_points), "-"],
    ...["1", "2", "3"].map((k) => [`Tier ${k}'s weight (HRS)`, cell(c.TIER_SEVERITY[k]), cell(tierOf(engages, k)),
      cell(tierOf(secret, k)), cell(tierOf(searched, k))]),
    [`The peak's share (the blend's alpha; this organisation: ${MODE[model.mode]})`, cell(share, { places: 5 }),
      cell(engages.peak_share), cell(secret.peak_share), cell(searched.peak_share)],
    ["The half-life (days)", cell(c.DECAY_HALF_LIFE_DAYS), cell(engages.feature_half_life_days, { note: " (fixed)" }),
      cell(secret.feature_half_life_days, { note: " (fixed)" }), cell(searched.half_life_days)],
  ];
}

function Weights({ model }) {
  const ids = useId();
  const { learned } = model;
  return (
    <div className="panel">
      <div className="panel-head"><h2 id={`${ids}-head`}>Today's weights beside the team's study</h2></div>
      <div className="panel-body">
        <P>Today's weights are the scoring engine's own, read live. The study's are frozen ({day(learned.date)}).{" "}
          {learned.source}</P>
        <P>{learned.units}</P>
      </div>
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={`${ids}-head`}>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Weight</th><th scope="col">Today</th><th scope="col">Learned: who engages next</th>
              <th scope="col">Learned: who gives a secret</th><th scope="col">His searched formula</th>
            </tr>
          </thead>
          <tbody>
            {weightRows(model).map(([name, ...cells]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {cells.map((v, i) => <td className="num" key={i}>{v}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollBox>
      <div className="panel-body">
        <h3 className="section-label">Caveats</h3>
        <ul>
          {learned.caveats.map((caveat) => <li key={caveat} className="int-intro">{caveat}</li>)}
        </ul>
      </div>
    </div>
  );
}

function Notes({ c }) {
  const p = c.CD_POINTS;
  return (
    <Panel title="What the steps alone do not say">
      <P><strong>Typing and sending are alternatives.</strong> Typing into a field without sending the form adds{" "}
        {figure(p.typed_no_submit)} points, sending it {figure(p.submitted)}: typing counts only when the form is not
        sent. So once the form is sent, the Type rung of the drawer's ladder goes dark.</P>
      <P><strong>A local run</strong> (Simulations) sends a credential-harvest or a link-only email only: its people
        cannot reach the download step ({figure(p.download)} points) or the chatbot's ({figure(p.chatbot_turn)} a turn,
        {" "}{figure(p.chatbot_disclosure)} for a secret told).</P>
      <P><strong>A change of the scoring model</strong> (Manage, Settings, Scoring model: the average, the peak or the
        blend, and its alpha) changes the HRS at the next Recompute and moves people between bands - and the
        remediation portal reads a person's band rising to High or Critical as a failure, so it gives them its
        "failure" modules.</P>
    </Panel>
  );
}

export default function ScoreCalculation({ tenantId, refreshKey, settings }) {
  const [model, setModel] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    let live = true;
    setModel(null);
    setErr("");
    getScoringModel(tenantId)
      .then((m) => live && setModel(m))
      .catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [tenantId, refreshKey]);

  if (!model) {
    return (
      <div className="fade-in">
        <div className="panel">
          <div className="panel-body">
            <p className="faint">{err ? `Couldn't load the scoring model: ${err}` : "Loading the scoring model..."}</p>
          </div>
        </div>
      </div>
    );
  }
  const c = model.constants;
  const person = settings?.person;
  return (
    <div className="fade-in stack">
      {person && <WhatIf key={person} tenantId={tenantId} personId={person} constants={c} />}
      <Formula model={model} />
      <HalfLife c={c} />
      <Example model={model} />
      <Bands c={c} />
      <Weights model={model} />
      <Notes c={c} />
      {!person && <WhatIfHow />}
    </div>
  );
}
