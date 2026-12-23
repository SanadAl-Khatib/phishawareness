import React, { useLayoutEffect, useRef } from "react";
import { localDateTime } from "../../time.js";
import { people } from "../shared.jsx";
import { SIMULATED_RUN, TIERS, names, vectorWords } from "./run.js";
import Said from "./Said.jsx";
import Status from "./Status.jsx";
import { toTheTop } from "./toTheTop.js";

// A run's head (Phase 9c, R10-a): its name and status, its five steps with those done filled, the one thing to do
// next, who did what and when, and - while it runs - Halt and Complete (decision 42 (1): the managers, who alone see
// this page). While it runs what is under it is watched, so it is short: its steps and its facts are folded away.
// `moved`: a line said here as the place it was for is gone - the button pressed with it, so the page has changed under
// the person: the head comes to the top of the window with it, once for each such line (N3653).

const NEXT = {
  empty: "Everyone this run was made for has been removed from the roster, so it cannot be drafted or sent. Make a new "
    + "run.",
  draft: "Next: draft its email.",
  approve: "Next: read the draft below, then approve it.",
  send: "Next: tick that the run is authorised, then send it.",
  running: "It is running: each person's email is in the demo inbox, and what they do with its link is recorded.",
  halted: "It was halted: its links record nothing any more, and it never runs again.",
  completed: "It is completed: its links record nothing any more.",
};

function Steps({ run, step }) {
  const sent = Boolean(run.sent_at);
  const halted = run.status === "halted";
  const steps = [["Drafted", sent || step === "approve" || step === "send"], ["Approved", sent || step === "send"],
    ["Sent", sent], ["Running", sent], [halted ? "Halted" : "Completed", halted || run.status === "completed"]];
  return (
    <ol className="ladder" role="list" aria-label="The run's steps">
      {steps.map(([name, done]) => (
        <li key={name} className={`rung${done ? ` reached ${name === "Halted" ? "sev-hi" : "sev-low"}` : ""}`}
            style={{ fontSize: 11.5 }}>
          {name}<span className="sr-only">{done ? ", done" : ", not yet"}</span>
        </li>
      ))}
    </ol>
  );
}

const byOn = (what, who, when) => `${what}${who ? ` by ${who}` : ""}, ${localDateTime(when)}.`;

export default function RunHead({ run, step, missing, heading, busy, note, moved, stale, onHalt, onComplete, onRead }) {
  const box = useRef(null);
  useLayoutEffect(() => { if (moved) toTheTop(box.current); }, [moved]);
  const wait = busy ? true : undefined;
  const next = step === "missing" ? `Next: draft the email still missing - for ${names(missing)}.` : NEXT[step];
  const running = run.status === "running";
  const facts = (
    <div className="countries-facts run-facts">
      <p>
        {TIERS[run.tier] || `Tier ${run.tier}`}, {vectorWords(run.vector)}, for {people(run.people.length)}
        {run.department ? ` of ${run.department}` : ", picked one by one"}.
      </p>
      <p>{byOn("Made", run.created_by, run.created_at)}</p>
      {run.sent_at && <p>{byOn("Sent", run.sent_by, run.sent_at)}</p>}
      {run.halted_at && <p>{byOn("Halted", run.halted_by, run.halted_at)}</p>}
      {run.completed_at && <p>{byOn("Completed", run.completed_by, run.completed_at)}</p>}
      <p className="faint">{SIMULATED_RUN}</p>
    </div>
  );
  return (
    <div className="panel" ref={box}>
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1}>{run.name}</h2>
        <div className="section-actions">
          {running && (
            <>
              <button type="button" className="btn btn-xs" onClick={onComplete} aria-disabled={wait}>
                {busy === "complete" ? "Completing..." : "Complete"}
              </button>
              <button type="button" className="btn btn-xs btn-danger" onClick={onHalt} aria-disabled={wait}>
                {busy === "halt" ? "Halting..." : "Halt"}
              </button>
            </>
          )}
          <Status status={run.status} />
        </div>
      </div>
      <div className={`panel-body${running ? " run-short" : ""}`}>
        {!running && <Steps run={run} step={step} />}
        <p className="run-next"><strong>{next}</strong></p>
        <Said note={note} at="run" />
        {stale && (
          <p className="banner banner-error flush">
            The run could not be read again: {stale}{" "}
            <button type="button" className="btn btn-xs" onClick={onRead}>Try again</button>
          </p>
        )}
        {!running ? facts : (
          <details className="run-about">
            <summary>About this run</summary>
            <Steps run={run} step={step} />
            {facts}
          </details>
        )}
      </div>
    </div>
  );
}
