import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { UNREAD_CHANGE, getIntegration, rotateSecret } from "../api.js";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";
import ServiceTokensPanel from "./integration/ServiceTokensPanel.jsx";
import StatusPanel from "./integration/StatusPanel.jsx";
import { CopyRow } from "./integration/util.jsx";
import ScrollBox from "./ScrollBox.jsx";
import { useLatest } from "../hooks.js";
import { SHOWN_ONCE, holdSecret } from "../away.js";

// GoPhish's section: what it holds, in one line (F2)
const GOPHISH_LINE = "Your GoPhish server: its campaigns read and started from here, its events sent here by its webhook.";

// Defined at module level, not inside Integration: a component created during
// render is a new type every render, so React would remount the row (and
// reset its Copy button) each time the page re-renders (audit M9).
function SecretRow({ label, set, revealed, failed, canRotate, busy, disabled, onRotate, buttonRef }) {
  // the button is tied to its row (A56b-3): NAMED for its secret, its own word first as it is seen (N1823, WCAG 2.5.3 -
  // "Rotate Webhook signing secret": a screen reader's list of buttons tells the three apart), and described, while it
  // is shown, by the row's failure - three buttons were "Rotate" alone, and the failure, once the alert above was
  // emptied, was tied to nothing. The secret's name is not its description too: never read twice
  const id = useId();
  const word = busy ? (set ? "Rotating..." : "Generating...") : set ? "Rotate" : "Generate";
  return (
    <div className="int-row">
      <div>
        <div className="int-label">{label}</div>
        <div className={`int-status ${set ? "ok" : "off"}`}>
          <span aria-hidden="true">{set ? "● " : "○ "}</span>{set ? "configured" : "not set"}
        </div>
        {revealed && (
          <CopyRow className="int-reveal" text={revealed} what="value" name={label}
                   after={<span className="faint"> - copy now; not shown again</span>}>
            <code>{revealed}</code>
          </CopyRow>
        )}
        {/* a rotation of this row that failed, said where its button is (A-1) - the alert above says it once */}
        {failed && <div className="field-err int-failed" id={`${id}-failed`}>{failed}</div>}
      </div>
      {/* busy: aria-disabled, never disabled - it keeps the keyboard focus (RA15); its words say what it does */}
      {canRotate && (
        <button className="btn-primary btn-sm" aria-disabled={disabled || undefined} onClick={onRotate} ref={buttonRef}
                aria-label={`${word} ${label}`} aria-describedby={failed ? `${id}-failed` : undefined}>
          {word}
        </button>
      )}
    </div>
  );
}

export default function Integration({ tenantId, role }) {
  const ids = useId();                // the GoPhish section's heading names it (F2)
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [cfg, setCfg] = useState(null);
  const [err, setErr] = useState("");
  const [revealed, setRevealed] = useState({}); // field -> value shown once
  const [busy, setBusy] = useState("");
  // field -> a rotation's failure, said in its own row too (A-1) - each row's until that row is tried again (R56-5)
  const [rowErr, setRowErr] = useState({});
  const buttons = useRef({});           // field -> its row's Rotate / Generate button (F58r-1)
  const latest = useLatest();

  const load = useCallback(() => {
    setErr("");
    const current = latest();
    getIntegration(tenantId)
      .then((c) => current() && setCfg(c))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);
  // a value just made is shown once: a page the browser gives back from its cache never shows it again - at the
  // return it leaves its row and the snippet, and its row says so (Phase 8, G1b - away.js); the row's line describes
  // its button, which then takes the focus that was in what went (F58r-1: returned)
  useEffect(() => {
    const shown = Object.keys(revealed).filter((field) => revealed[field]);
    if (!shown.length) return undefined;
    return holdSecret(() => {
      setRevealed((m) => ({ ...m, ...Object.fromEntries(shown.map((field) => [field, null])) }));
      setRowErr((m) => ({ ...m, ...Object.fromEntries(shown.map((field) =>
        [field, `${SHOWN_ONCE} If you did not copy it, rotate it to get a new one.`])) }));
      return shown.map((field) => buttons.current[field]);
    });
  }, [revealed]);

  const rotate = async (field, label) => {
    if (busy) return;                 // one secret at a time: the others refuse while it is on its way
    // its button said Generate: no value was there before - its words, if its answer cannot be read, speak of none (I1)
    const first = !cfg[`${field}_set`];
    // ... and so does its question: the value named as its row names it, no old value that stops working (I1b, N2406);
    // a rotation of a value that is there asks as it always did
    if (!window.confirm(first ? `Generate ${label}? Its value is shown only once.`
      : `Rotate ${field.replace("_", " ")}? The old value stops working immediately, ` +
        `and the new value is shown only once.`)) return;
    setBusy(field);
    setErr("");                       // each action starts clean: the same error again is said again
    setRowErr((m) => ({ ...m, [field]: "" }));         // ... and its own row - another row's failure stays
    // a value was made: the row says so at once - "configured", its button Rotate - without waiting for the re-read,
    // so the line's "Rotate" names the button beside it, and a value made here is never "Generate"d over unsaid (I1)
    const made = () => setCfg((c) => ({ ...c, [`${field}_set`]: true }));
    try {
      const r = await rotateSecret(tenantId, field, { first });
      setRevealed((m) => ({ ...m, [field]: r.value }));
      made();
      load();
    } catch (e) {
      // a new value was made but cannot be shown (C-4): the one shown before no longer works - it goes, from its row
      // and the snippet, and the row says what the server holds (R-4); a refusal made nothing: what is shown stays
      if (e.code === UNREAD_CHANGE) {
        setRevealed((m) => ({ ...m, [field]: null }));
        made();
        load();
      }
      setErr(e.message);
      setRowErr((m) => ({ ...m, [field]: e.message }));
    } finally { setBusy(""); }
  };

  // only a page that never loaded is replaced by the error: after a rotate the
  // new value must stay on screen even if the refresh fails
  if (err && !cfg) return <div className="center-msg">Couldn't load integration config: {err}</div>;
  if (!cfg) return <div className="center-msg"><span className="spinner" />Loading...</div>;

  const tokenForSnippet = revealed.ingest_token || "<YOUR_BEACON_INGEST_TOKEN>";
  const snippet =
`<script>
  window.PHISH_BEACON = {
    endpoint: "${cfg.beacon_url.split("?")[0]}",
    tenantId: "${cfg.tenant_id}",
    token:    "${tokenForSnippet}"
  };
</script>
<script src="beacon.js" defer></script>`;

  const secret = (label, field, set) => (
    <SecretRow label={label} set={set} revealed={revealed[field]} canRotate={isAdmin}
               failed={rowErr[field] || ""} buttonRef={(el) => { buttons.current[field] = el; }}
               busy={busy === field} disabled={!!busy} onRotate={() => rotate(field, label)} />
  );

  return (
    <div className="fade-in">
      {/* a live region present from the start: an error that appears in it is said (RA15) - above the panels'
          column, where an empty one takes no gap of its own */}
      <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
      {/* how the sources are doing; then GoPhish, one section - its sync, its campaign control and its webhook,
          headed one level under it; then the directory, the beacon, the portal's token, the service tokens (F2,
          his 1.2 - the service tokens kept: his older page predates them) */}
      <div className="int-wrap">
      <StatusPanel tenantId={tenantId} />
      <section className="int-section" aria-labelledby={`${ids}-gophish`}>
        <div className="int-section-head">
          <h2 id={`${ids}-gophish`}>GoPhish</h2>
          <p>{GOPHISH_LINE}</p>
        </div>
        <GoPhishSyncPanel tenantId={tenantId} role={role} />
        <GoPhishControlPanel tenantId={tenantId} role={role} />
        <div className="panel">
          <div className="panel-head"><h3>GoPhish webhook</h3></div>
          <div className="panel-body">
            <p className="faint int-intro">
              Point your GoPhish webhook here to feed real campaign events (sent / opened / clicked /
              submitted / reported) into the scoring pipeline. Set the secret below as the
              webhook's signing key.
            </p>
            {/* each Copy named for what it copies (C-LAST-2): the two addresses told apart in a list of buttons */}
            <CopyRow className="int-url" text={cfg.webhook_url} what="address" name="webhook address">
              <code>{cfg.webhook_url}</code>
            </CopyRow>
            {secret("Webhook signing secret", "webhook_secret", cfg.webhook_secret_set)}
          </div>
        </div>
      </section>
      <DirectoryPanel tenantId={tenantId} role={role} />

      <div className="panel">
        <div className="panel-head"><h2>Landing-page beacon</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            The beacon adds the richer signals GoPhish can't see - dwell time, credential-field
            focus, and typing-without-submitting. It sends <strong>metadata only</strong>; it never
            reads or transmits what a person types. The server takes them only from pages at an address
            in <code>CORS_ORIGINS</code> (in <code>backend/.env</code>), so a landing page at another
            address must be listed there; never list one on the console's own host or domain
            (<code>docs/GoPhish_Integration.md</code>, section 5). Host <code>beacon.js</code> (in the repo under
            <code> instrumentation/</code>) on your landing page and add this snippet:
          </p>
          <CopyRow className="int-url" text={cfg.beacon_url} what="address" name="beacon address">
            <code>{cfg.beacon_url}</code>
          </CopyRow>
          {secret("Beacon ingest token", "ingest_token", cfg.ingest_token_set)}
          <div className="int-snippet">
            <CopyRow className="int-snippet-head" text={snippet} what="snippet" name="Landing-page snippet">
              <span className="int-label" id={`${ids}-snippet`}>Landing-page snippet</span>
            </CopyRow>
            {/* code keeps its lines (N1733): where it is wider than the page it scrolls sideways in a box the keyboard
                reaches - Tab, then the arrow keys - named by its label, as the console's tables (the fifth browser
                look's B5-3: the <pre> scrolled by itself, out of the keyboard's reach) */}
            <ScrollBox className="int-snippet-box" labelledBy={`${ids}-snippet`}><pre>{snippet}</pre></ScrollBox>
            <div className="faint">
              The beacon identifies each person by GoPhish's recipient id, which it reads from
              the landing-page URL (<code>?rid=...</code>) - no email address or campaign id goes
              in the page, and one snippet serves every campaign that reuses it. Add{" "}
              <code>{'rid: "{{.RId}}"'}</code> only if your landing-page URL doesn't carry the rid.
              In GoPhish, set the page's Capture Submitted Data ON and Capture Passwords OFF (see{" "}
              <code>instrumentation/README.md</code>).
              {/* not after a rotation that could not be shown (R-4): the value saved before no longer works */}
              {revealed.ingest_token === undefined && cfg.ingest_token_set &&
                " The token isn't shown here for security - paste the value you saved when you generated it."}
            </div>
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head"><h2>Awareness &amp; Remediation Portal</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            The separate Portal service authenticates its background automation (pulling scores,
            pushing risk floors and in-person marks) with this token instead of an operator login -
            it can reach only the portal signal endpoints, nothing else in Manage. Generate it here,
            then paste it into the Portal's Settings screen.
          </p>
          {secret("Portal service token", "portal_service_token", cfg.portal_service_token_set)}
        </div>
      </div>

      {isAdmin && <ServiceTokensPanel tenantId={tenantId} />}
      </div>
    </div>
  );
}
