import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { useLatest } from "../hooks.js";
import { getRunContext, listRuns } from "../simApi.js";
import ScrollBox from "./ScrollBox.jsx";
import RunForm from "./simulations/RunForm.jsx";
import RunList from "./simulations/RunList.jsx";
import RunView from "./simulations/RunView.jsx";
import { SIMULATED_RUN } from "./simulations/run.js";

// Simulations (Phase 9c, R10 - PLAN_PHASE9C_BUILD.md section 7): an organisation's small local runs, for its managers
// (App shows it to them alone; the server refuses anyone else). This view reads what a run needs (the context: the
// super administrator's permission, the company profile, the events) and the runs, and shows the list with the form
// of a new one - or the one run opened (simulations/RunView.jsx: its draft, approval, send, halt and completion).
// The run opened has no address of its own: App hands this view no settings, so a reload comes back to the list.
// Built from the console's own parts (A1: its accessibility is Phase 10's).
const NOT_ALLOWED = "No new run yet: the super administrator has not allowed this organisation to draft with Claude, "
  + "on the AI provider page.";
const NO_PROFILE = "No new run yet: this organisation has no company profile, and a draft is written from one.";

export default function Simulations({ tenantId }) {
  const id = useId();
  const latestContext = useLatest();
  const latestRuns = useLatest();                          // each read its own: a second latest() ends the first's
  const [context, setContext] = useState(null);
  const [contextErr, setContextErr] = useState("");
  const [runs, setRuns] = useState(null);
  const [runsErr, setRunsErr] = useState("");
  const [making, setMaking] = useState(false);
  const [said, setSaid] = useState("");
  const [open, setOpen] = useState(null);                  // {id, made}: the run opened - `made`: just made here
  const toggle = useRef(null);

  const loadContext = useCallback(() => {
    const current = latestContext();
    setContextErr("");
    getRunContext(tenantId).then((c) => current() && setContext(c))
      .catch((e) => current() && setContextErr(e.message));
  }, [tenantId, latestContext]);
  const loadRuns = useCallback(() => {
    const current = latestRuns();
    if (!current()) return;                                // the view is gone
    setRunsErr("");
    listRuns(tenantId).then((r) => current() && setRuns(r)).catch((e) => current() && setRunsErr(e.message));
  }, [tenantId, latestRuns]);
  useEffect(() => { loadContext(); loadRuns(); }, [loadContext, loadRuns]);

  // a run made after its form was left - cancelled, or another run opened, which stays: the list has it
  const openNow = useRef(null);
  openNow.current = open;
  const late = (words) => { loadRuns(); if (!openNow.current) setSaid(words); };
  const show = (run) => { setMaking(false); setSaid(""); setOpen(run); };
  if (open) {
    return <RunView key={open.id} tenantId={tenantId} id={open.id} made={open.made} context={context}
                    onBack={() => { setOpen(null); loadContext(); loadRuns(); }} />;
  }

  const why = context && (!context.ticked ? NOT_ALLOWED : !context.profile ? NO_PROFILE : "");
  return (
    <div className="stack fade-in">
      <div className="panel">
        <div className="panel-head">
          <h2 id={`${id}-head`}>Runs</h2>
          <div className="section-actions">
            {context && !why && (
              <button type="button" className="btn btn-xs" ref={toggle}
                      onClick={() => { setSaid(""); setMaking((v) => !v); }}>{making ? "Cancel" : "+ New run"}</button>
            )}
          </div>
        </div>
        <div className="panel-body">
          <p className="faint int-intro" style={{ margin: 0 }}>
            {SIMULATED_RUN} Claude, or a simulated writer, drafts the email; nothing is sent until you approve the draft
            and tick that the run is authorised.
          </p>
          {why && (
            <p className="banner banner-info flush" style={{ marginTop: 12 }}>
              {why} <button type="button" className="btn btn-xs" onClick={loadContext}>Check again</button>
            </p>
          )}
          {contextErr && (
            <p className="banner banner-error flush" style={{ marginTop: 12 }}>
              Couldn&apos;t read what a new run needs: {contextErr}{" "}
              <button type="button" className="btn btn-xs" onClick={loadContext}>Try again</button>
            </p>
          )}
        </div>
        {making && !why && (
          <RunForm tenantId={tenantId} cap={context.per_run_cap}
                   onMade={(run, there) => (there ? show({ id: run.id, made: run })
                     : late(`"${run.name}" was made all the same: it is in the list below.`))}
                   onUnread={(words, there) => {
                     late(words);
                     if (there) { setMaking(false); toggle.current?.focus(); }
                   }} />
        )}
        <div role="status" className={said ? "banner banner-ok" : undefined}>{said}</div>
        <div role="alert" className={runsErr ? "banner banner-error" : undefined}>
          {runsErr && `Couldn't load the runs: ${runsErr}`}
        </div>
        <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={`${id}-head`}>
          {runsErr ? (
            <div className="center-msg">
              <button type="button" className="btn" onClick={loadRuns}>Try again</button>
            </div>
          ) : !runs ? <div className="center-msg"><span className="spinner" />Loading the runs...</div>
            : <RunList runs={runs} onOpen={(rid) => show({ id: rid, made: null })} />}
        </ScrollBox>
      </div>
    </div>
  );
}
