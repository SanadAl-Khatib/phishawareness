import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { UNREAD_CHANGE } from "../../api.js";
import { getRunExplanation } from "../../explainApi.js";
import { useLatest } from "../../hooks.js";
import { getMessages, openMessage, reportMessage } from "../../simApi.js";
import DemoInbox from "./DemoInbox.jsx";
import LiveTrace from "./LiveTrace.jsx";
import RunCalculation from "./RunCalculation.jsx";
import { NOTHING } from "./Said.jsx";
import { numbered } from "./run.js";
import { toTheTop } from "./toTheTop.js";
import { useRunPoll } from "./useRunPoll.js";

// A run once it is sent (Phase 9c, R10-b, R10-c): its demo inbox and its live trace, side by side on a wide screen -
// press in the one, watch the other - and what those events come to under both (C6), for the one person chosen in any.
// - What follows the run is read on ONE timer, useRunPoll's: the trace, and beside it the run's explanation (MORE).
// - Open and Report, one at a time: each answers the message as it is after it. One writer of the messages at a time
//   (hooks.js useLatest), so a read that answers late never closes what an Open opened.
// - A refusal is the server's own sentence, and an answer that cannot be read is said as asked for (UNREAD_CHANGE):
//   after either the inbox is read again - and the run (`onStale`), which may have ended meanwhile. The trace is asked
//   at once after an Open or a Report, and an email opened or reported elsewhere is so here as the trace hears it.
// - The person shown is the first by name until one is chosen. Once they are gone - removed from the roster - nobody
//   is, until one is picked: what was pressed for them is never pressed for the next. The inbox is read again when the
//   trace has other people than it - once for each such answer, and never while an Open or a Report is on its way: the
//   read would take their answer's place -, and a refusal about an email that is gone is said at
//   the inbox's top, with their name.
// - `remember`: RunView's list of everyone the page has seen in the run, those given to it added: people of one name are
//   numbered among them, so that one keeps the number - and is named with it - when the other, or they, are gone.
// - While it runs it is what is watched: it comes to the top of the window when it appears - the run just sent, or a
//   running one opened -, and never again by itself. Not when it appears because a press was refused, the run running
//   already (`below`): the head, which says so, is what comes to the top then (RunHead.jsx).
const MORE = { explanation: getRunExplanation };

export default function RunLive({ tenantId, run, remember, onStale, below }) {
  const latest = useLatest();
  const box = useRef(null);
  const watched = useRef(false);                           // brought to the top, or left under the head: once
  const [messages, setMessages] = useState(null);
  const [error, setError] = useState("");
  const [chosen, setChosen] = useState(null);              // the person's employee_id; null until the inbox is read
  const [busy, setBusy] = useState("");                    // "open:<message id>" or "report:<message id>"
  const [note, setNote] = useState(NOTHING);
  const { answers, failed, late, live, atEnd, ask } = useRunPoll({ tenantId, run, more: MORE, onEnded: onStale });

  const read = useCallback(() => {
    const current = latest();
    setError("");
    getMessages(tenantId, run.id).then((all) => {
      if (!current()) return;
      setMessages(all);
      setChosen((c) => c || (all.length ? all[0].employee_id : null));
    }).catch((e) => current() && setError(e.message));
  }, [tenantId, run.id, latest]);
  useEffect(() => { read(); }, [read]);
  useLayoutEffect(() => {
    if (run.status !== "running" || watched.current) return;
    watched.current = true;
    if (!below) toTheTop(box.current);
  }, [run.status, below]);

  async function standIn(what, call, message) {
    if (busy) return;
    setNote(NOTHING);
    setBusy(`${what}:${message.id}`);
    const current = latest();
    try {
      const after = await call(tenantId, run.id, message.id);
      if (!current()) return;
      setMessages((all) => all.map((m) => (m.id === after.id ? after : m)));
      setError("");
      ask();
    } catch (e) {
      const unread = e.code === UNREAD_CHANGE;
      if (!current()) return;
      const why = e.status === 404 ? `Nothing was recorded for ${message.full_name}: ${e.message}.` : e.message;
      setNote({ at: message.id, name: message.full_name, err: unread ? "" : why, ok: unread ? why : "" });
      read();
      onStale();
    } finally { setBusy(""); }
  }

  // the people of the trace, while they are not the inbox's: the inbox is read again, once for each such answer
  const ids = (list) => (list ? list.map((x) => x.employee_id).sort().join() : null);
  const [inTrace, inInbox] = [ids(answers.trace?.people), ids(messages)];
  useEffect(() => {
    if (!busy && inTrace !== null && inInbox !== null && inTrace !== inInbox) read();
  }, [busy, inTrace, inInbox, read]);

  const everyone = remember([...(messages || []), ...(answers.trace?.people || [])]);
  const inbox = messages && numbered(messages, everyone);
  const trace = answers.trace && { ...answers.trace, people: numbered(answers.trace.people, everyone) };
  const all = inbox?.length ? inbox : trace?.people || [];
  const person = chosen || all[0]?.employee_id;
  const one = all.find((x) => x.employee_id === person);
  const signs = trace?.people.find((p) => p.employee_id === person);
  const name = numbered(everyone).find((x) => x.employee_id === person)?.full_name;
  // ended as soon as the trace says so: the run's own read, asked for then, says who ended it
  const running = run.status === "running" && (answers.trace?.status || "running") === "running";
  return (
    <>
      <div className="sim-live" ref={box}>
        <DemoInbox messages={inbox} error={error} onReload={() => !busy && read()} person={person} name={name}
                   onChoose={setChosen}
                   opened={one?.opened_at || signs?.opened_at} reported={one?.reported_at || signs?.reported_at}
                   running={running} busy={busy} note={note}
                   onOpen={(m) => standIn("open", openMessage, m)}
                   onReport={(m) => standIn("report", reportMessage, m)} />
        <LiveTrace run={run} trace={trace} running={running} live={live} late={late} failed={failed.trace}
                   atEnd={atEnd} onAsk={ask} person={person} name={name} onChoose={setChosen} />
      </div>
      <RunCalculation tenantId={tenantId} run={run} trace={trace} explanation={answers.explanation}
                      failed={failed} running={running} live={live} late={late} atEnd={atEnd} onAsk={ask}
                      person={person} onChoose={setChosen} />
    </>
  );
}
