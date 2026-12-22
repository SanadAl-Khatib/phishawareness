import React, { useCallback, useEffect, useRef, useState } from "react";
import { UNREAD_CHANGE } from "../../api.js";
import { focusIsStill, useLatest } from "../../hooks.js";
import { approveDraft, completeRun, draftRun, getRun, haltRun, sendRun } from "../../simApi.js";
import DraftCard from "./DraftCard.jsx";
import DraftStep from "./DraftStep.jsx";
import RunHead from "./RunHead.jsx";
import RunPeople from "./RunPeople.jsx";
import { NOTHING } from "./Said.jsx";
import SendStep from "./SendStep.jsx";
import { EVENTS_MAX, progress } from "./run.js";

// One run, step by step (Phase 9c, R10-a - R10 (a)): draft -> approve -> send -> running -> halted or completed. The
// run as the server last answered it decides what is shown (run.js `progress`): what a state does not allow is not
// there - a draft run has no Halt, a sent one no Draft, Approve or Send, an ended one no button at all.
// - One change at a time: each handler refuses while another is on its way. Each answers the run as it is after it;
//   one writer of it at a time (hooks.js useLatest), so a read that answers late never puts back what a change made.
// - A refusal is the server's own sentence, beside the button that asked - and the run is read again, as it may have
//   changed (sent in another tab, a cap reached); a change whose answer cannot be read is said as made (UNREAD_CHANGE)
//   and read again too. A line whose place is gone is said in the run's head.
// - Halt and Complete ask first: an ended run never runs again (decision 42).
const HALT_ASK = "Halt this run? Its links record nothing any more, and it can never run again.";
const COMPLETE_ASK = "Complete this run? Its links record nothing any more, and it can never run again.";

export default function RunView({ tenantId, id, made = null, context, onBack }) {
  const latest = useLatest();
  const [run, setRun] = useState(made);
  const [readErr, setReadErr] = useState("");
  const [busy, setBusy] = useState("");          // "claude[:<kind>]", "simulated", "kept", "approve:<id>", "send" ...
  const [note, setNote] = useState(NOTHING);
  const [refused, setRefused] = useState(null);            // {kind}: the last request to draft was refused
  const [picked, setPicked] = useState(null);              // the events ticked; null: as they come (below)
  const heading = useRef(null);
  const back = useRef(null);

  const read = useCallback(() => {
    const current = latest();
    setReadErr("");
    return getRun(tenantId, id).then((r) => current() && setRun(r)).catch((e) => current() && setReadErr(e.message));
  }, [tenantId, id, latest]);
  useEffect(() => { if (!made) read(); }, [made, read]);
  useEffect(() => { (heading.current || back.current)?.focus(); }, []);     // the button that opened it is gone

  // `what`: the button's word while it is on its way; `at`: where its line is said; `ok`: what it did. `stay`: the
  // page keeps its place when the button is gone. Answers whether it was refused.
  async function act(what, at, ok, call, { stay = false } = {}) {
    if (busy) return false;
    const from = document.activeElement;
    setNote(NOTHING);
    setBusy(what);
    const current = latest();
    try {
      const r = await call();
      if (!current()) return false;
      setRun(r);
      setReadErr("");
      setNote({ at, err: "", ok });
      if (focusIsStill(from) && !what.startsWith("claude")) heading.current?.focus({ preventScroll: stay });
      return false;
    } catch (e) {
      const unread = e.code === UNREAD_CHANGE;
      if (!current()) return false;
      setNote({ at, err: unread ? "" : e.message, ok: unread ? e.message : "" });
      read();
      return !unread;
    } finally { setBusy(""); }
  }

  async function draft(body) {
    if (busy) return;
    const what = body.use === "claude" && body.kind ? `claude:${body.kind}` : body.use;
    const no = await act(what, "draft", "", () => draftRun(tenantId, id, body), { stay: true });
    setRefused(no && body.use !== "simulated" ? { kind: body.kind } : null);
  }
  // The events a draft may use: the newest ten until some are picked - read from the context as it is now, which may be
  // answered after the run is opened. None read: none are named, and the server takes the newest itself.
  const chosen = picked || (context?.events || []).slice(0, EVENTS_MAX).map((e) => e.id);
  const claude = (kind) => draft({ use: "claude", ...(context ? { events: chosen } : {}), ...(kind ? { kind } : {}) });
  const approve = (part) => act(`approve:${part.written.id}`, part.kind, "Approved.",
    () => approveDraft(tenantId, id, part.written.id), { stay: true });
  const send = (authorised) => act("send", "send", "", () => sendRun(tenantId, id, authorised));
  const halt = () => !busy && window.confirm(HALT_ASK) && act("halt", "run", "", () => haltRun(tenantId, id));
  const complete = () => !busy && window.confirm(COMPLETE_ASK)
    && act("complete", "run", "", () => completeRun(tenantId, id));

  const again = () => !busy && read();                     // never over a change on its way
  const goBack = <div><button type="button" className="btn" ref={back} onClick={onBack}>Back to the runs</button></div>;
  if (!run) {
    return (
      <div className="stack fade-in">
        {goBack}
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
      </div>
    );
  }

  const { kinds, missing, step } = progress(run);
  const unsent = run.status === "draft";
  const sendable = step === "send" || step === "missing";
  const written = kinds.filter((k) => k.written);
  const places = unsent ? ["draft", ...written.map((k) => k.kind), ...(sendable ? ["send"] : [])] : [];
  const line = places.includes(note.at) ? note : { ...note, at: "run" };
  return (
    <div className="stack fade-in">
      {goBack}
      <RunHead run={run} step={step} missing={missing} heading={heading} busy={busy} note={line} stale={readErr}
               onHalt={halt} onComplete={complete} onRead={again} />
      {/* WHERE THE REST OF A RUN MOUNTS, once it is sent (run.sent_at), in this order - each a panel of its own that
          reads its own data for (tenantId, run.id), in a file of its own beside this one:
          - R10-b, the demo inbox: each person's message with its link (GET .../sim/runs/{id}/messages);
          - R10-c, the live trace: who opened, clicked, submitted, reported (polled while run.status is "running");
          - CC-b, the run's calculation: what the run did to the scores. */}
      {unsent && (
        <DraftStep run={run} kinds={kinds} missing={missing} context={context} chosen={chosen} onChoose={setPicked}
                   busy={busy} note={line} refused={refused} onClaude={claude} onDraft={draft} onRead={again} />
      )}
      {written.map((k) => (
        <DraftCard key={k.kind} part={k} two={run.tier === 3 && kinds.length > 1} sent={Boolean(run.sent_at)}
                   busy={busy} note={line} onApprove={approve} onAgain={claude} />
      ))}
      {sendable && <SendStep run={run} missing={missing} busy={busy} note={line} onSend={send} />}
      <RunPeople run={run} />
    </div>
  );
}
