import React from "react";
import { localDate } from "../time.js";

// A draft in our fixed frame (Phase 9c, K8 - PLAN_PHASE9C_BUILD.md 5.7; the gate's 4.4 and 4.10 (e)): the From line,
// the subject, the greeting, the paragraphs, the button and the sign-off - EVERY FIELD REACT TEXT: whatever a field
// holds (a tag, a script, a character reference) is shown as the text it is, never made into an element. The output
// gate strips markup on the server (backend app/ai/gate.py); the frame never relies on it. K8's sample draft shows in
// it; R10's approval preview and demo inbox reuse it. Its props (BD-03), exactly as 5.7 writes them:
// - senderName, senderAddress: the From line - a sample draft's sender is the draft's sender role, with no address
//   (an empty address draws the name alone - N3174); R3's message fills both (N3109);
// - subject, greeting, paragraphs (a list), buttonLabel, signOff: the draft's gated fields;
// - link (or none): the button's address - a link only when it is an http(s) address (our traced link, R3), opened
//   apart with no referrer; any other value draws the button's words alone (R10 checks the link's shape too, SR-14);
// - simulated: the simulated provider wrote it - labelled "Simulated - not written by Claude" (simulated.py LABEL);
// - keptFrom (a time, or none): a kept draft - "Kept from <date>" (N3118).
// Its two parts - the labels, and the words with the button - are the demo inbox's email's too (simulations/Mail.jsx).
// Built from the console's own parts (A1: its accessibility is Phase 10's).
export const SIMULATED = "Simulated - not written by Claude";
const WEB = /^https?:\/\//i;

const FRAME = { border: "1px solid var(--line)", borderRadius: "var(--radius)", background: "var(--ink-750)",
                padding: "14px 16px", overflowWrap: "anywhere" };
const HEAD = { display: "grid", gridTemplateColumns: "auto 1fr", gap: "4px 12px", margin: "0 0 12px",
               paddingBottom: 10, borderBottom: "1px solid var(--line-soft)", fontSize: 13 };
const LABEL = { color: "var(--text-faint)", margin: 0 };
const VALUE = { margin: 0 };

export function FrameLabels({ simulated, keptFrom }) {
  if (!simulated && !keptFrom) return null;
  return (
    <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
      {simulated && <span className="chip band-Moderate">{SIMULATED}</span>}
      {keptFrom && <span className="faint">Kept from {localDate(keptFrom)}</span>}
    </div>
  );
}

export function FrameBody({ greeting, paragraphs, buttonLabel, signOff, link }) {
  const href = typeof link === "string" && WEB.test(link) ? link : null;
  return (
    <>
      <p>{greeting}</p>
      {paragraphs.map((text, i) => <p key={i}>{text}</p>)}
      <p>
        {href ? (
          <a className="btn btn-primary" href={href} target="_blank" rel="noopener noreferrer">{buttonLabel}</a>
        ) : <span className="btn btn-primary">{buttonLabel}</span>}
      </p>
      <p>{signOff}</p>
    </>
  );
}

export default function DraftFrame({ senderName, senderAddress, subject, greeting, paragraphs, buttonLabel, signOff,
                                     link = null, simulated, keptFrom = null }) {
  return (
    <article className="draft-frame" style={FRAME}>
      <FrameLabels simulated={simulated} keptFrom={keptFrom} />
      <dl style={HEAD}>
        <dt style={LABEL}>From</dt>
        <dd style={VALUE}>
          {senderName}{senderAddress ? <> <span className="mono">&lt;{senderAddress}&gt;</span></> : null}
        </dd>
        <dt style={LABEL}>Subject</dt>
        <dd style={{ ...VALUE, fontWeight: 600 }}>{subject}</dd>
      </dl>
      <FrameBody greeting={greeting} paragraphs={paragraphs} buttonLabel={buttonLabel} signOff={signOff} link={link} />
    </article>
  );
}
