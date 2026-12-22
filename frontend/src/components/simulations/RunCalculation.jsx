import React, { useCallback, useEffect, useId, useState } from "react";
import { getScoringModel } from "../../explainApi.js";
import { useLatest } from "../../hooks.js";
import { figure } from "../ScoreExplanation.jsx";
import ScrollBox from "../ScrollBox.jsx";
import { BandChip, Meter } from "../shared.jsx";
import { PROTECTIVE, workedOut } from "./calculation.js";
import { State } from "./LiveTrace.jsx";
import { whenOf } from "./trace.js";

// How a sent run's events come to a score (Phase 9c, C6; decisions 23 (1), 29 (1)), under its demo inbox and its live
// trace, for the person chosen in any of the three: each signal in the trace's own words and colours with what it added
// to the depth, or why it added nothing; the depth x their tier's weight = r, the risk of this campaign, as the drawer
// writes it; and the HRS before the run and now, each in its band. Everyone in the run is under it, a line each.
// - The trace and the scores are the poll's last answers (useRunPoll.js, RunLive's: no timer here); the points and the
//   weights, which no event changes, are read once (the scoring model - a read that is no poll).
// - The depth is the trace's and the HRS the run's explanation's, the server's own figures, which a Recompute stores; r
//   is worked out from the depth by the engine's rule (calculation.js).
// - The trace lists everyone, the explanation those who have not left (tr-2): who is missing there is not scored.
const MODE = {
  average: "is the average of all their campaigns, older ones counting less, so a mild one can lower it.",
  peak: "is the worst of all their campaigns, older ones counting less.",
  blend: "blends the worst and the average of all their campaigns, older ones counting less, so a mild one can lower it.",
};
const RISK = "the risk of this campaign (r)";
const signed = (n) => (n > 0 ? `+${figure(n, 1)}` : figure(n, 1));

function Steps({ steps, sentAt }) {
  return (
    <ol className="trace-steps calc-steps">
      {steps.map((s) => (
        <li key={s.key} className={`trace-step tone-${s.tone}${s.reached ? " on" : ""}`}>
          <span className="trace-dot" />
          <span>
            <span className="trace-words">{s.words}</span>
            {s.note && <> <span className="trace-note faint">{s.note}</span></>}
          </span>
          {s.at && <time className="mono" dateTime={s.at}>{whenOf(s.at, sentAt)}</time>}
          <span className={`calc-points mono${s.points || s.key === "reported" ? "" : " none"}`}>{s.gave}</span>
        </li>
      ))}
    </ol>
  );
}

const Part = ({ value, words }) => (
  <div className="calc-part">
    <div className="calc-figure mono">{value}</div>
    <div className="calc-words faint">{words}</div>
  </div>
);
const Sign = ({ children }) => <span className="calc-sign mono faint">{children}</span>;

function Score({ words, hrs, band }) {
  return (
    <div className="calc-score">
      <div className="calc-words faint">{words}</div>
      <div className="calc-line"><span className="calc-figure mono">{hrs.toFixed(1)}</span> <BandChip band={band} /></div>
      <Meter value={hrs} />
    </div>
  );
}

function One({ person: p, run, tier, model, scores }) {
  const w = workedOut(run.vector, p, tier, model.constants);
  const mine = scores?.find((x) => x.employee_id === p.employee_id);
  return (
    <div className="calc-one">
      <div>
        <h3>{p.full_name}</h3>
        <Steps steps={w.steps} sentAt={run.sent_at} />
        <p className="calc-total">
          {w.sum ? <span className="mono">{w.sum}</span>
            : <span>{w.rule === PROTECTIVE ? "reported without engaging: the depth is 0"
              : w.depth ? "as the server adds it up" : "nothing added yet"}</span>}
          <span className="mono">= {figure(w.depth)}</span>
        </p>
      </div>
      <div>
        <div className="calc-equation">
          {w.rule === PROTECTIVE ? (
            <Part value={figure(w.risk)} words={`${RISK}: the protective credit, in place of ${figure(w.depth)} x `
              + figure(w.weight)} />
          ) : (
            <>
              <Part value={figure(w.depth)} words="the depth (CD)" /><Sign>x</Sign>
              <Part value={figure(w.weight)} words={`Tier ${tier}'s weight`} /><Sign>=</Sign>
              <Part value={figure(w.risk)} words={RISK} />
            </>
          )}
        </div>
        {mine && (
          <>
            <div className="calc-scores">
              {mine.band_before && <Score words="HRS before the run" hrs={mine.hrs_before} band={mine.band_before} />}
              <Score words="HRS now" hrs={mine.hrs_now} band={mine.band_now} />
            </div>
            <p className="calc-share">
              {w.onlySent ? "Only sent so far: this run is no part of the HRS until the person does something."
                : `Without this run it would be ${mine.hrs_without_run.toFixed(1)} now: the run's share is `
                  + `${signed(mine.run_share)}.`}
            </p>
            <p className="calc-how faint">The HRS {MODE[model.mode]}</p>
          </>
        )}
        {scores && !mine && (
          <p className="calc-share">{p.full_name} has left the organisation - not scored, so no HRS before or now.</p>
        )}
      </div>
    </div>
  );
}

function Everyone({ people, run, tierOf, model, scores, chosen, onChoose }) {
  const id = useId();
  return (
    <>
      <h3 className="section-label" id={id}>Everyone in the run</h3>
      <ScrollBox labelledBy={id}>
        <table className="table calc-people">
          <thead>
            <tr>
              <th scope="col">Name</th><th scope="col" className="num">Depth (CD)</th>
              <th scope="col" className="num">Tier&apos;s weight</th><th scope="col" className="num">Risk (r)</th>
              <th scope="col">HRS before</th><th scope="col">HRS now</th>
            </tr>
          </thead>
          <tbody>
            {people.map((p) => {
              const w = workedOut(run.vector, p, tierOf(p), model.constants);
              const x = scores?.find((s) => s.employee_id === p.employee_id);
              return (
                <tr key={p.employee_id} className={p === chosen ? "chosen" : undefined}>
                  <th scope="row" className="name">
                    <button type="button" className="name-btn" aria-pressed={p === chosen}
                            onClick={() => onChoose(p.employee_id)}>{p.full_name}</button>
                  </th>
                  <td className="num">{figure(w.depth)}</td>
                  {w.rule === PROTECTIVE ? <td className="calc-credit faint">protective credit</td>
                    : <td className="num">x {figure(w.weight)}</td>}
                  <td className="num">{figure(w.risk)}</td>
                  {scores && !x ? (
                    <td colSpan={2} className="calc-hrs faint">left the organisation - not scored</td>
                  ) : (
                    <>
                      <td className="calc-hrs">
                        {x?.band_before && <><span className="mono">{x.hrs_before.toFixed(1)}</span> <BandChip band={x.band_before} /></>}
                      </td>
                      <td className="calc-hrs">
                        {x && <><span className="mono">{x.hrs_now.toFixed(1)}</span> <BandChip band={x.band_now} /></>}
                      </td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollBox>
    </>
  );
}

// `trace`, `explanation`: the poll's last answers (none yet: undefined); `failed`: why the last read of each failed, by
// its name; `running`, `live`, `onAsk`, `person`, `onChoose`: as the live trace has them
export default function RunCalculation({ tenantId, run, trace, explanation, failed, running, live, onAsk, person,
                                         onChoose }) {
  const latest = useLatest();
  const [model, setModel] = useState(null);
  const [modelErr, setModelErr] = useState("");
  const read = useCallback(() => {
    const current = latest();
    setModelErr("");
    getScoringModel(tenantId).then((m) => current() && setModel(m)).catch((e) => current() && setModelErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { read(); }, [read]);

  const people = trace?.people || [];
  if (trace && !people.length) return null;                // nobody is left in the run: the live trace says so
  const one = people.find((p) => p.employee_id === person);
  const tierOf = (p) => run.people.find((x) => x.employee_id === p.employee_id)?.effective_tier || run.tier;
  const scores = explanation?.people;
  const why = failed.explanation;
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>The calculation</h2>
        <State running={running} live={live} failed={failed.trace || why} />
      </div>
      <div className="panel-body">
        {modelErr ? (
          <p className="banner banner-error flush">
            <span>The points each step gives could not be read: {modelErr}</span>{" "}
            <button type="button" className="btn btn-xs" onClick={read}>Try again</button>
          </p>
        ) : !trace && failed.trace ? (
          <p className="center-msg">Nothing to work out: the trace above could not be read.</p>
        ) : (!trace || !model) && <p className="center-msg"><span className="spinner" />Reading the calculation...</p>}
        {trace && model && (
          <>
            {one && <One key={person} person={one} run={run} tier={tierOf(one)} model={model} scores={scores} />}
            {(people.length > 1 || !one) && (
              <Everyone people={people} run={run} tierOf={tierOf} model={model} scores={scores} chosen={one}
                        onChoose={onChoose} />
            )}
            {/* one place for both, as the live trace's: a poll that fails moves nothing on the page */}
            <p className={`trace-foot${why ? " failed" : ""}`}>
              {why ? (
                <>
                  The scores could not be read{live ? " just now" : ""}: {why.message}{" "}
                  {live ? "They are asked again by themselves."
                    : <button type="button" className="btn btn-xs" onClick={onAsk}>Try again</button>}
                </>
              ) : 'The whole formula, with every weight: "How this score is calculated", in the menu.'}
            </p>
          </>
        )}
      </div>
    </div>
  );
}
