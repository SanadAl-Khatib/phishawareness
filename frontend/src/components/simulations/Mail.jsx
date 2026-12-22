import React from "react";
import { localDateTime } from "../../time.js";
import { FrameBody, FrameLabels } from "../DraftFrame.jsx";

// One person's email as the demo inbox shows it (Phase 9c, R10-b): an email, not a form - its subject, who it is from,
// whom it is to and when, and once `open` its words and its one button (DraftFrame's own parts: every field React text,
// the button the message's traced link, opened apart with no referrer - simApi.js took no link of another shape).
// Closed, it is what an inbox shows of an email nobody has opened.
const initials = (name) => name.split(/\s+/).map((word) => /[\p{L}\p{N}]/u.exec(word)?.[0] || "").join("").slice(0, 2);

export default function Mail({ message: m, open }) {
  return (
    <article className={`mail${open ? "" : " unread"}`}>
      <FrameLabels simulated={m.simulated} keptFrom={m.kept_from_at} />
      <h3 className="mail-subject">{m.subject}</h3>
      <div className="mail-head">
        <span className="avatar" aria-hidden="true">{initials(m.sender_name)}</span>
        <div className="mail-who">
          <div><strong>{m.sender_name}</strong> <span className="mono faint">&lt;{m.sender_address}&gt;</span></div>
          <div className="faint">to {m.full_name}</div>
        </div>
        <time className="faint" dateTime={m.sent_at}>{localDateTime(m.sent_at)}</time>
      </div>
      {open ? (
        <div className="mail-body">
          <FrameBody greeting={m.body.greeting} paragraphs={m.body.paragraphs} buttonLabel={m.body.button_label}
                     signOff={m.body.sign_off} link={m.link} />
        </div>
      ) : <p className="mail-closed faint">Not opened yet - press Open to open it as {m.full_name} would.</p>}
    </article>
  );
}
