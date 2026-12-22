import React, { useCallback, useEffect, useState } from "react";
import { UNREAD_CHANGE } from "../../api.js";
import { useLatest } from "../../hooks.js";
import { getMessages, openMessage, reportMessage } from "../../simApi.js";
import DemoInbox from "./DemoInbox.jsx";
import LiveTrace from "./LiveTrace.jsx";
import { NOTHING } from "./Said.jsx";
import { useRunPoll } from "./useRunPoll.js";

// A run once it is sent (Phase 9c, R10-b, R10-c): its demo inbox and its live trace, side by side on a wide screen -
// press in the one, watch the other - for the one person chosen in either.
// - What follows the run is read on ONE timer, useRunPoll's: the trace, and what is read beside it (`more` - below).
// - Open and Report, one at a time: each answers the message as it is after it. One writer of the messages at a time
//   (hooks.js useLatest), so a read that answers late never closes what an Open opened.
// - A refusal is the server's own sentence, and an answer that cannot be read is said as asked for (UNREAD_CHANGE):
//   after either the inbox is read again - and the run (`onStale`), which may have ended meanwhile. The trace is asked
//   at once after an Open or a Report, and an email opened or reported elsewhere is so here as the trace hears it.
export default function RunLive({ tenantId, run, onStale }) {
  const latest = useLatest();
  const [messages, setMessages] = useState(null);
  const [error, setError] = useState("");
  const [chosen, setChosen] = useState(null);              // the employee_id; null: the first by name
  const [busy, setBusy] = useState("");                    // "open:<message id>" or "report:<message id>"
  const [note, setNote] = useState(NOTHING);
  const { answers, failed, live, ask } = useRunPoll({ tenantId, run, onEnded: onStale });

  const read = useCallback(() => {
    const current = latest();
    setError("");
    getMessages(tenantId, run.id).then((all) => current() && setMessages(all))
      .catch((e) => current() && setError(e.message));
  }, [tenantId, run.id, latest]);
  useEffect(() => { read(); }, [read]);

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
      setNote({ at: message.id, err: unread ? "" : e.message, ok: unread ? e.message : "" });
      read();
      onStale();
    } finally { setBusy(""); }
  }

  const all = messages?.length ? messages : answers.trace?.people || [];
  const one = all.find((x) => x.employee_id === chosen) || all[0];
  const signs = answers.trace?.people.find((p) => p.employee_id === one?.employee_id);
  // ended as soon as the trace says so: the run's own read, asked for then, says who ended it
  const running = run.status === "running" && (answers.trace?.status || "running") === "running";
  return (
    <>
      <div className="sim-live">
        <DemoInbox messages={messages} error={error} onReload={read} person={one?.employee_id} onChoose={setChosen}
                   opened={one?.opened_at || signs?.opened_at} reported={one?.reported_at || signs?.reported_at}
                   running={running} busy={busy} note={note}
                   onOpen={(m) => standIn("open", openMessage, m)}
                   onReport={(m) => standIn("report", reportMessage, m)} />
        <LiveTrace run={run} trace={answers.trace} running={running} live={live} failed={failed.trace} onAsk={ask}
                   person={one?.employee_id} name={one?.full_name} onChoose={setChosen} />
      </div>
      {/* WHERE THE RUN'S CALCULATION MOUNTS (CC-b, C6): a panel across the page, for `one.employee_id` - what each
          event added to the depth and what it does to the score. Its read goes on the poll above, never on a timer of
          its own: a constant of this module, `const MORE = { explanation: getRunExplanation }` ((tenantId, runId) => a
          promise), given to useRunPoll as `more: MORE`; then `answers.explanation`, and `failed.explanation` when its
          last read failed. The trace lists everyone, the explanation the active people only: join by employee_id. */}
    </>
  );
}
