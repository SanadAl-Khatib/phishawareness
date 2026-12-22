import React from "react";
import Mail from "./Mail.jsx";
import Said from "./Said.jsx";
import { whenOf } from "./trace.js";

// The demo inbox of a sent run (Phase 9c, R10-b; R8; decision 22 (1)): one person's email at a time, the person chosen
// here or in the live trace. Nothing was sent by email, and it says so. While the run is running an email is closed
// until it is opened for the person: Open and "Report phishing" stand in for them - the label says whom - and each is
// recorded as theirs, once. An ended run's emails are all read, and nothing more is offered (the server refuses it).
// Nobody is chosen once the person shown is gone (`name`: theirs), until one is picked.
// `messages`: null until they are read; `opened`, `reported`: when the person's email was, or null.
export default function DemoInbox({ messages, error, onReload, person, name, onChoose, opened, reported, running, busy,
                                    note, onOpen, onReport }) {
  const message = messages?.find((m) => m.employee_id === person);
  const lost = note.at && messages && !messages.some((m) => m.id === note.at);     // said about an email now gone
  const wait = busy ? true : undefined;
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Demo inbox</h2>
        <span className="tag">on this PC - nothing was sent by email</span>
      </div>
      <div className="panel-body">
        {error && (
          <p className="banner banner-error flush">
            <span>Couldn&apos;t read the inbox: {error}</span>{" "}
            <button type="button" className="btn btn-xs" onClick={onReload}>Try again</button>
          </p>
        )}
        {!messages && !error && <p className="center-msg"><span className="spinner" />Reading the inbox...</p>}
        {messages && !messages.length && (
          <p className="center-msg">
            No emails are left - everyone this run was sent to has been removed from the roster.
          </p>
        )}
        {lost && <Said note={note} at={note.at} />}
        {messages?.length > 0 && (
          <div className="who-pick" role="group" aria-label="Whose inbox">
            {messages.map((m) => (
              <button key={m.id} type="button" aria-pressed={m === message} onClick={() => onChoose(m.employee_id)}>
                {m.full_name}
              </button>
            ))}
          </div>
        )}
        {messages?.length > 0 && !message && (
          <p className="center-msg">{name} is no longer in this run. Choose whose email to read.</p>
        )}
        {message && (
          <>
            <div className="stand-in">
              {running ? <p>You stand in for <strong>{message.full_name}</strong></p>
                : <p>This run has ended: nothing more is recorded.</p>}
              <div className="section-actions">
                {opened ? <span className="tag">opened {whenOf(opened, message.sent_at)}</span> : running && (
                  <button type="button" className="btn btn-primary" aria-disabled={wait}
                          onClick={() => onOpen(message)}>
                    {busy === `open:${message.id}` ? "Opening..." : "Open"}
                  </button>
                )}
                {reported ? (
                  <span className="tag reported">reported {whenOf(reported, message.sent_at)}</span>
                ) : running && (
                  <button type="button" className="btn" onClick={() => onReport(message)} aria-disabled={wait}>
                    {busy === `report:${message.id}` ? "Reporting..." : "Report phishing"}
                  </button>
                )}
              </div>
            </div>
            <Said note={note} at={message.id} />
            <Mail message={message} open={Boolean(opened) || !running} />
            {!message.link && (
              <p className="field-hint">
                This email has no link: the person&apos;s own is gone, so nothing can be recorded from it.
              </p>
            )}
            {running && (
              <p className="field-hint">
                Open and Report phishing are recorded as theirs, once each. The email&apos;s button opens our own
                landing page in a new tab.
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
