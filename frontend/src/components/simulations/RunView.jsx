import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLatest } from "../../hooks.js";
import { getRun } from "../../simApi.js";
import RunHead from "./RunHead.jsx";
import RunPeople from "./RunPeople.jsx";
import { NOTHING } from "./Said.jsx";
import { progress } from "./run.js";

// One run (Phase 9c, R10-a).
export default function RunView({ tenantId, id, made = null, onBack }) {
  const latest = useLatest();
  const [run, setRun] = useState(made);
  const [readErr, setReadErr] = useState("");
  const heading = useRef(null);
  const back = useRef(null);

  const read = useCallback(() => {
    const current = latest();
    setReadErr("");
    return getRun(tenantId, id).then((r) => current() && setRun(r)).catch((e) => current() && setReadErr(e.message));
  }, [tenantId, id, latest]);
  useEffect(() => { if (!made) read(); }, [made, read]);
  useEffect(() => { (heading.current || back.current)?.focus(); }, []);     // the button that opened it is gone

  const { missing, step } = run ? progress(run) : {};
  return (
    <div className="stack fade-in">
      <div><button type="button" className="btn" ref={back} onClick={onBack}>Back to the runs</button></div>
      {!run ? (
        <div className="panel">
          <div className="panel-head"><h2>The run</h2></div>
          <div role="alert" className={readErr ? "banner banner-error" : undefined}>
            {readErr && `Couldn't load the run: ${readErr}`}
          </div>
          <div className="panel-body">
            {readErr ? <button type="button" className="btn btn-xs" onClick={read}>Try again</button>
              : <p className="center-msg"><span className="spinner" />Loading the run...</p>}
          </div>
        </div>
      ) : (
        <>
          <RunHead run={run} step={step} missing={missing} heading={heading} note={NOTHING} />
          <RunPeople run={run} />
        </>
      )}
    </div>
  );
}
