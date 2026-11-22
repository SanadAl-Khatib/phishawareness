import React from "react";
import { useSaid } from "../hooks.js";
import { localDate } from "../time.js";

// The recovery codes of two-step sign-in (Phase 6b): the server shows them
// once and keeps only their hashes, so this is the person's one chance to
// keep them - listed, copied, or saved as a text file. The screen that shows
// them goes on (`onDone`) only when the person says they have them.
const FILE = "phishawareness-recovery-codes.txt";
export const REVOKE_AFTER_MS = 60_000;      // how long the file's address outlives the click

function asFile(codes, email) {
  return [
    `PhishAwareness recovery codes for ${email}`,
    `Made on ${localDate(new Date().toISOString())}. Earlier codes of this account no longer work.`,
    "",
    ...codes,
    "",
    "Each code signs you in once when you cannot use your authenticator app.",
    "Keep this file somewhere safe - not on the phone that has the app.",
    "",
  ].join("\r\n");
}

export default function RecoveryCodes({ codes, email, doneLabel = "I have saved them", onDone }) {
  // said into an emptied region a moment later: the same sentence twice is heard twice (review FX12)
  const [said, say] = useSaid();

  async function copy() {
    try {
      await navigator.clipboard.writeText(codes.join("\n"));
      say("Copied.");
    } catch {
      // no clipboard (a page not served over HTTPS), or the browser refused
      say("Could not copy them - select the codes and copy them yourself.");
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([asFile(codes, email)], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = FILE;
    document.body.appendChild(a);
    a.click();
    a.remove();
    // a browser may fetch the file after the click - and the page cannot know
    // whether it was saved (a blocked download): it says what it did (review FX9)
    setTimeout(() => URL.revokeObjectURL(url), REVOKE_AFTER_MS);
    say(`Download started - check that ${FILE} was saved.`);
  }

  return (
    <div className="recovery-codes">
      <p>
        Each of these codes signs you in once when you cannot use your authenticator app. They are
        shown only now - keep them somewhere safe, not on the phone that has the app.
      </p>
      {/* role: a list styled without bullets stays a list for every screen reader */}
      <ul className="codes" role="list" aria-label="Recovery codes">
        {codes.map((code) => <li key={code}><code>{code}</code></li>)}
      </ul>
      <div className="form-actions">
        <button type="button" className="btn" onClick={copy}>Copy</button>
        <button type="button" className="btn" onClick={download}>Download as a text file</button>
      </div>
      {/* a live region present from the start: what appears in it is announced */}
      <div role="status" className="said">{said}</div>
      <button type="button" className="primary-btn" onClick={onDone}>{doneLabel}</button>
    </div>
  );
}
