import React from "react";
import { Icon } from "../icons.jsx";
import { pointsOf, signals, whenOf } from "./trace.js";
import { LATE_MS } from "./useRunPoll.js";

// The live trace of a sent run (Phase 9c, R10-c; R9; decision 23 (1)): what the people did, as it comes. The person
// chosen - here or in the demo inbox beside it -, large: the depth, and each signal in the order it comes, lit as it
// arrives, with its time; under them everyone in the run, a line each: their signals, the furthest one, their depth.
// It draws the poll's last answer (useRunPoll.js) and says when that is not up to date; nothing here moves when a poll
// brings nothing new - so no "read at" time.
const toneOf = (list) => list.filter((s) => s.reached && s.key !== "reported").pop()?.tone || "plain";

function One({ person: p, run }) {
  const list = signals(run.vector, p);
  const points = pointsOf(run.vector, p);
  return (
    <>
      <div className="trace-head">
        <h3>{p.full_name}</h3>
        <div><span className="trace-number">{p.compromise_depth}</span> <span className="faint">depth</span></div>
      </div>
      <div className="trace-bar"><div className={`tone-${toneOf(list)}`} style={{ width: `${points.share}%` }} /></div>
      <p className="trace-share faint">{points.words}</p>
      <ol className="trace-steps">
        {list.map((s) => (
          <li key={s.key} className={`trace-step tone-${s.tone}${s.reached ? " on" : ""}`}>
            <span className="trace-dot" />
            <span className="trace-words">{s.words}</span>
            {s.note && <span className="trace-note faint">{s.note}</span>}
            {s.at && <time className="mono" dateTime={s.at}>{whenOf(s.at, run.sent_at)}</time>}
          </li>
        ))}
      </ol>
    </>
  );
}

function Line({ person: p, run, chosen, onChoose }) {
  const list = signals(run.vector, p);
  const last = list.filter((s) => s.reached).pop();
  return (
    <li>
      <button type="button" className="trace-line" aria-pressed={chosen} onClick={() => onChoose(p.employee_id)}>
        <span className="trace-name">{p.full_name}</span>
        <span className="trace-rungs">
          {list.map((s) => <span key={s.key} className={`trace-rung tone-${s.tone}${s.reached ? " on" : ""}`} />)}
        </span>
        <span className="trace-last">
          {last ? `${last.short} ${whenOf(last.at, run.sent_at)}`.trim() : "Nothing yet"}
        </span>
        <span className="trace-points mono">{p.compromise_depth}</span>
      </button>
    </li>
  );
}

// How current what a panel draws is. "As it ended" is said over figures read after the end alone (`atEnd`): Halt pressed,
// what is shown is from before it until that read has answered, and stays so when it fails or is late (N3655)
export function State({ running, live, late, failed, atEnd }) {
  if (failed || late || (running && !live)) {
    return <span className="chip band-High"><span className="dot" />not up to date</span>;
  }
  if (running) return <span className="chip band-Low"><span className="dot" />live</span>;
  return <span className="tag">{atEnd ? "as it ended" : "reading how it ended"}</span>;
}

// `trace`: the last answer (none yet: undefined); `running`: it still comes; `live`: it is asked again by itself;
// `late`: the server has not answered for a while; `failed`: why the last read failed; `atEnd`: it was read after the
// end; `person`: the employee_id chosen, `name`: theirs, in the run or gone from it
export default function LiveTrace({ run, trace, running, live, late, failed, atEnd, onAsk, person, name, onChoose }) {
  const people = trace?.people || [];
  const one = people.find((p) => p.employee_id === person);
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Live trace</h2>
        <State running={running} live={live} late={late} failed={failed} atEnd={atEnd} />
      </div>
      <div className="panel-body">
        {!trace && !failed && <p className="center-msg"><span className="spinner" />Reading the trace...</p>}
        {one && <One key={person} person={one} run={run} />}
        {trace && !one && (
          <p className="center-msg">{people.length ? `${name} is no longer in this run.`
            : "Nobody is left in this run - everyone it was sent to has been removed from the roster."}</p>
        )}
        {(people.length > 1 || (people.length === 1 && !one)) && (
          <ul className="trace-people" aria-label="Everyone in the run">
            {people.map((p) => (
              <Line key={p.employee_id} person={p} run={run} chosen={p === one} onChoose={onChoose} />
            ))}
          </ul>
        )}
        {/* one place for both, so a poll that fails and the next that does not move nothing on the page */}
        <p className={`trace-foot${failed || late ? " failed" : ""}`}>
          {late ? (
            `The server has not answered for ${LATE_MS / 1000} seconds: the trace is as it was last read, and goes on `
              + "when it does."
          ) : failed ? (
            <>
              The trace could not be read{live ? " just now" : ""}: {failed.message}{" "}
              {live ? "It is asked again by itself."
                : <button type="button" className="btn btn-xs" onClick={onAsk}>Try again</button>}
            </>
          ) : (
            <>
              <Icon name="recompute" />Press Recompute, at the top of the page, to bring People and the Overview along.
            </>
          )}
        </p>
      </div>
    </div>
  );
}
