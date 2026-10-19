import React from "react";
import { useSaid } from "../hooks.js";
import QrCode from "./QrCode.jsx";

// What a person adds to their authenticator app (the backend's
// TwoStepSecret): the QR code to scan, and the same key as text for an app
// that cannot scan - shown in groups of four, copied without the spaces.
const QR_NAME = "QR code with this account's key for the authenticator app - the same key is written below";

export default function TwoStepKey({ secret, qr }) {
  // said into an emptied region a moment later: the same sentence twice is heard twice (review FX12)
  const [said, say] = useSaid();

  async function copy() {
    try {
      await navigator.clipboard.writeText(secret.replace(/\s/g, ""));
      say("Key copied.");
    } catch {
      // no clipboard (a page not served over HTTPS), or the browser refused
      say("Could not copy it - select the key and copy it yourself.");
    }
  }

  return (
    <div className="twostep-key">
      <QrCode rows={qr} label={QR_NAME} />
      <p className="note">Cannot scan it? Type this key into the app instead (time-based, 6 digits):</p>
      <div className="key-row">
        <code className="key">{secret}</code>
        <button type="button" className="btn btn-xs" onClick={copy}>Copy key</button>
      </div>
      {/* a live region present from the start: what appears in it is announced */}
      <div role="status" className="said">{said}</div>
    </div>
  );
}
