import React, { useCallback, useEffect, useRef, useState } from "react";
import { UNREAD_CHANGE } from "../../api.js";
import { focusIsStill, useLatest } from "../../hooks.js";
import { approveDraft, completeRun, draftRun, getRun, haltRun, sendRun } from "../../simApi.js";
import DraftCard from "./DraftCard.jsx";
import DraftStep from "./DraftStep.jsx";
import RunHead from "./RunHead.jsx";
import RunLive from "./RunLive.jsx";
import RunPeople from "./RunPeople.jsx";
import { NOTHING } from "./Said.jsx";
import SendStep from "./SendStep.jsx";
import { EVENTS_MAX, newest, numbered, progress, shownDrafts, standing } from "./run.js";

// One run, step by step (Phase 9c, R10-a - R10 (a)): draft -> approve -> send -> running -> halted or completed. The
// run as the server last answered it decides what is shown (run.js `progress`): what a state does not allow is not
// there - a draft run has no Halt, a sent one no Draft, Approve or Send, an ended one no button at all.
// - One change at a time: each handler refuses while another is on its way. Each answers the run as it is after it;
//   one writer of it at a time (hooks.js useLatest), so a read that answers late never puts back what a change made.
// - A refusal is the server's own sentence, beside the button that asked - and the run is read again, as it may have
//   changed (sent in another tab, a cap reached); a change whose answer cannot be read is said as made (UNREAD_CHANGE)
//   and read again too. A line whose place is gone is said in the run's head, which then comes into sight.
// - What else asks for the run to be read - the poll, the inbox - asks it only while no change is on its way (`again`):
//   the read would take its answer's place, and a refused Halt would never be said.
// - A refused request to Claude offers the simulated and the kept drafts (decision 15), each kind's until a draft of it
//   comes: any read may bring it - an earlier request's -, and one used for the other kind takes nothing away. The line of
//   any refused request to draft goes the same way (run.js `standing`): once what it asked for is there.
// - Halt and Complete ask first: an ended run never runs again (decision 42).
const HALT_ASK = "Halt this run? Its links record nothing any more, and it can never run again.";
const COMPLETE_ASK = "Complete this run? Its links record nothing any more, and it can never run again.";

export default function RunView({ tenantId, id, made = null, context, onBack }) {
  const latest = useLatest();
  const [run, setRun] = useState(made);
  const [readErr, setReadErr] = useState("");
  const [busy, setBusy] = useState("");          // "claude[:<kind>]", "simulated", "kept", "approve:<id>", "send" ...
  const [note, setNote] = useState(NOTHING);
  const busyNow = useRef("");                              // ... as it is now, for a call made in an earlier render
  const [refused, setRefused] = useState(null);            // {kind, over}: the last request to Claude that was refused
  const [unmet, setUnmet] = useState(null);                // {kind, over, note}: the last to draft at all, and its line
  const [picked, setPicked] = useState(null);              // the events ticked; null: as they come (below)
  const heading = useRef(null);
  const back = useRef(null);
  const seen = useRef(new Map());                          // everyone the page has seen in this run, by their id

  const read = useCallback(() => {
    const current = latest();
    setReadErr("");
    return getRun(tenantId, id).then((r) => current() && setRun(r)).catch((e) => current() && setReadErr(e.message));
  }, [tenantId, id, latest]);
  useEffect(() => { if (!made) read(); }, [made, read]);
  useEffect(() => { (heading.current || back.current)?.focus(); }, []);     // the button that opened it is gone

  // `what`: the button's word while it is on its way; `at`: where its line is said; `ok`: what it did. `stay`: the
  // page keeps its place when the button is gone. Answers the refusal's note - or null: it was not refused.
  async function act(what, at, ok, call, { stay = false } = {}) {
    if (busyNow.current) return null;
    const from = document.activeElement;
    setNote(NOTHING);
    busyNow.current = what;
    setBusy(what);
    const current = latest();
    try {
      const r = await call();
      if (!current()) return null;
      setRun(r);
      setReadErr("");
      setNote({ at, err: "", ok });
      if (focusIsStill(from) && !what.startsWith("claude")) heading.current?.focus({ preventScroll: stay });
      return null;
    } catch (e) {
      const unread = e.code === UNREAD_CHANGE;
      if (!current()) return null;
      const said = { at, err: unread ? "" : e.message, ok: unread ? e.message : "" };
      setNote(said);
      read();
      return unread ? null : said;
    } finally {
      busyNow.current = "";
      setBusy("");
    }
  }

  // `at`: the draft's panel, or the card it was asked from. What is offered is Claude's refusal's alone, and a draft that
  // comes ends it for its own kind by itself: a simulated or a kept one that fails is there to be tried again.
  async function draft(body, at = "draft") {
    if (busy) return;
    const kind = body.use === "kept" ? run.kept.find((k) => k.id === body.draft)?.kind : body.kind;
    const over = newest(progress(run).kinds);
    const what = body.use === "claude" && body.kind ? `claude:${body.kind}` : body.use;
    const no = await act(what, at, "", () => draftRun(tenantId, id, body), { stay: true });
    if (!no) return;
    setUnmet({ kind, over, note: no });
    if (body.use === "claude") setRefused({ kind, over });
  }
  // The events a draft may use: the newest ten until some are picked - read from the context as it is now, which may be
  // answered after the run is opened. None read: none are named, and the server takes the newest itself.
  const chosen = picked || (context?.events || []).slice(0, EVENTS_MAX).map((e) => e.id);
  const claude = (kind, at) => draft({ use: "claude", ...(context ? { events: chosen } : {}),
                                       ...(kind ? { kind } : {}) }, at);
  const approve = (part) => act(`approve:${part.written.id}`, part.kind, "Approved.",
    () => approveDraft(tenantId, id, part.written.id), { stay: true });
  const send = (authorised) => act("send", "send", "", () => sendRun(tenantId, id, authorised, shownDrafts(run)));
  const halt = () => !busy && window.confirm(HALT_ASK) && act("halt", "run", "", () => haltRun(tenantId, id));
  const complete = () => !busy && window.confirm(COMPLETE_ASK)
    && act("complete", "run", "", () => completeRun(tenantId, id));

  const again = () => !busyNow.current && read();          // never over a change on its way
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

  // whom people of one name are numbered among: those `list` adds, and everyone since the page opened - gone or not
  const remember = (list) => {
    for (const p of list) seen.current.set(p.employee_id, { employee_id: p.employee_id, full_name: p.full_name });
    return [...seen.current.values()];
  };
  const shown = { ...run, people: numbered(run.people, remember(run.people)) };     // (RunLive numbers its own)
  const { kinds, missing, step } = progress(shown);
  const unsent = run.status === "draft";
  const sendable = step === "send" || step === "missing";
  const written = kinds.filter((k) => k.written);
  const draftable = unsent && step !== "empty";
  const places = draftable ? ["draft", ...written.map((k) => k.kind), ...(sendable ? ["send"] : [])] : [];
  const offer = standing(refused, kinds);
  const told = unmet && note === unmet.note && !standing(unmet, kinds) ? NOTHING : note;
  const line = places.includes(told.at) ? told : { ...told, at: "run" };
  const moved = line !== told && told.at !== "run" && (told.err || told.ok) ? told : null;
  return (
    <div className="stack fade-in">
      {goBack}
      <RunHead run={shown} step={step} missing={missing} heading={heading} busy={busy} note={line} moved={moved}
               stale={readErr} onHalt={halt} onComplete={complete} onRead={again} />
      {/* once it is sent: its demo inbox and what comes of it (RunLive.jsx) */}
      {!unsent && <RunLive tenantId={tenantId} run={run} remember={remember} onStale={again} below={Boolean(moved)} />}
      {draftable && (
        <DraftStep run={shown} kinds={kinds} missing={missing} context={context} chosen={chosen} onChoose={setPicked}
                   busy={busy} note={line} refused={offer} onClaude={claude} onDraft={draft} onRead={again} />
      )}
      {written.map((k) => (
        <DraftCard key={k.kind} part={k} two={run.tier === 3 && kinds.length > 1} sent={Boolean(run.sent_at)}
                   busy={busy} note={line} onApprove={approve} onAgain={(kind) => claude(kind, kind)} />
      ))}
      {/* another draft to send, another tick (N3475) - one approved by someone else since, too */}
      {sendable && (
        <SendStep key={shownDrafts(run).join()} run={run} missing={missing} busy={busy} note={line} onSend={send} />
      )}
      <RunPeople run={shown} />
    </div>
  );
}
