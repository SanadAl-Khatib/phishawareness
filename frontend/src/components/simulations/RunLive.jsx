import React, { useCallback, useEffect, useState } from "react";
import { UNREAD_CHANGE } from "../../api.js";
import { useLatest } from "../../hooks.js";
import { getMessages, openMessage, reportMessage } from "../../simApi.js";
import DemoInbox from "./DemoInbox.jsx";
import { NOTHING } from "./Said.jsx";

// A run once it is sent (Phase 9c, R10-b): its demo inbox, for the person chosen.
// - Open and Report, one at a time: each answers the message as it is after it. One writer of the messages at a time
//   (hooks.js useLatest), so a read that answers late never closes what an Open opened.
// - A refusal is the server's own sentence, and an answer that cannot be read is said as asked for (UNREAD_CHANGE):
//   after either the inbox is read again - and the run (`onStale`), which may have ended meanwhile.
export default function RunLive({ tenantId, run, onStale }) {
  const latest = useLatest();
  const [messages, setMessages] = useState(null);
  const [error, setError] = useState("");
  const [chosen, setChosen] = useState(null);              // the employee_id; null: the first by name
  const [busy, setBusy] = useState("");                    // "open:<message id>" or "report:<message id>"
  const [note, setNote] = useState(NOTHING);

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
    } catch (e) {
      const unread = e.code === UNREAD_CHANGE;
      if (!current()) return;
      setNote({ at: message.id, err: unread ? "" : e.message, ok: unread ? e.message : "" });
      read();
      onStale();
    } finally { setBusy(""); }
  }

  const message = messages?.find((m) => m.employee_id === chosen) || messages?.[0];
  return (
    <DemoInbox messages={messages} error={error} onReload={read} person={message?.employee_id} onChoose={setChosen}
               opened={message?.opened_at} reported={message?.reported_at} running={run.status === "running"}
               busy={busy} note={note} onOpen={(m) => standIn("open", openMessage, m)}
               onReport={(m) => standIn("report", reportMessage, m)} />
  );
}
