import React from "react";
import { modelName, redFlagsLine, took, usd } from "../../draftWords.js";
import { localDate, localDateTime } from "../../time.js";
import DraftFrame from "../DraftFrame.jsx";
import Said from "./Said.jsx";
import { TIER2, names } from "./run.js";

// The newest draft of one kind (Phase 9c, R10-a; R2): in our frame as one person of the run will receive it (its
// `preview`, N3463), who wrote it and what it cost, the red flags it holds for the debrief, and its approval - this
// one draft's, by its id (SR-04). In a run with two kinds each says whose it is and can be written again alone. Once
// the run is sent it is read only, as written: each person's own message is in the demo inbox.
// Every field is React text (DraftFrame): a tag in a draft is shown, never made.

// who wrote it - a kept draft is a copy of one approved for an earlier run (decision 34)
function wrote(d) {
  if (d.provider === "simulated") return "Written by the simulated provider - nothing was sent to Claude.";
  const model = modelName(d.model_served || d.model_asked || "Claude");
  if (d.kept_from_at) {
    return `Copied from an approved draft of an earlier run, written by ${model} on ${localDate(d.kept_from_at)} - `
      + "nothing was sent to Claude for it.";
  }
  const cost = `${d.elapsed_ms === null || d.elapsed_ms === undefined ? "" : `${took(d.elapsed_ms)}, `}`
    + `an estimated ${usd(d.cost_micro_usd, 4)}`;
  const at = localDateTime(d.created_at);
  return d.rescued
    ? `${modelName(d.model_asked || "The model asked")} declined, and ${model} wrote it, ${at} (${cost}).`
    : `Written by ${model}, ${at} (${cost}).`;
}

export default function DraftCard({ part, two, sent, busy, note, onApprove, onAgain }) {
  const d = part.written;
  const framed = d.preview;
  const mail = framed ? { ...framed.body, senderName: framed.sender_name, senderAddress: framed.sender_address,
                          subject: framed.subject }
    : { ...d.content, senderName: d.content.sender_role, senderAddress: "" };
  const flags = redFlagsLine(d.content.red_flags);
  const wait = busy ? true : undefined;
  const title = !two ? "The draft" : part.kind === TIER2 ? "The Tier 2 draft" : "The draft from their manager";
  return (
    <div className="panel">
      <div className="panel-head">
        <h2>{title}</h2>
        {d.status === "approved" ? <span className="chip band-Low"><span className="dot" />approved</span>
          : <span className="pill">{framed ? "waits for approval" : "not approved"}</span>}
      </div>
      <div className="panel-body">
        <p className="faint int-intro">
          {two && part.people.length > 0 && `For ${names(part.people)}. `}
          {sent ? "As it was written - each person's own message, with their name, is in the demo inbox."
            : framed ? `As ${part.people[0]?.full_name || framed.full_name} will receive it:`
              : "Nobody in this run is sent this draft now."}
        </p>
        <DraftFrame senderName={mail.senderName} senderAddress={mail.senderAddress} subject={mail.subject}
                    greeting={mail.greeting} paragraphs={mail.paragraphs} buttonLabel={mail.button_label}
                    signOff={mail.sign_off} simulated={d.provider === "simulated"} keptFrom={d.kept_from_at} />
        <div className="countries-facts" style={{ margin: "12px 0 0" }}>
          <p>{wrote(d)}</p>
          {flags && <p>{flags} They are for the debrief - the email never shows them.</p>}
          {d.approved_at && (
            <p>Approved{d.approved_by ? ` by ${d.approved_by}` : ""}, {localDateTime(d.approved_at)}.</p>
          )}
        </div>
        <Said note={note} at={part.kind} />
        {framed && (
          <div className="form-actions">
            {d.status === "ready" && (
              <button type="button" className="btn btn-primary" onClick={() => onApprove(part)} aria-disabled={wait}>
                {busy === `approve:${d.id}` ? "Approving..." : "Approve this draft"}
              </button>
            )}
            {two && (
              <button type="button" className="btn" onClick={() => onAgain(part.kind)} aria-disabled={wait}>
                {busy === `claude:${part.kind}` ? "Writing it again..." : "Write this one again with Claude"}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
