import React, { useEffect, useState } from "react";
import { getIntegration, rotateSecret } from "../api.js";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";
import StatusPanel from "./integration/StatusPanel.jsx";
import { Copy } from "./integration/util.jsx";

export default function Integration({ tenantId, role }) {
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [cfg, setCfg] = useState(null);
  const [err, setErr] = useState("");
  const [revealed, setRevealed] = useState({}); // field -> value shown once
  const [busy, setBusy] = useState("");

  const load = () => {
    setErr("");
    getIntegration(tenantId).then(setCfg).catch((e) => setErr(e.message));
  };
  useEffect(load, [tenantId]);

  const rotate = async (field) => {
    if (!window.confirm(
      `Rotate ${field.replace("_", " ")}? The old value stops working immediately, ` +
      `and the new value is shown only once.`)) return;
    setBusy(field);
    try {
      const r = await rotateSecret(tenantId, field);
      setRevealed((m) => ({ ...m, [field]: r.value }));
      load();
    } catch (e) { setErr(e.message); }
    finally { setBusy(""); }
  };

  if (err) return <div className="center-msg">Couldn't load integration config: {err}</div>;
  if (!cfg) return <div className="center-msg"><span className="spinner" />Loading...</div>;

  const tokenForSnippet = revealed.ingest_token || "<YOUR_BEACON_INGEST_TOKEN>";
  const snippet =
`<script>
  window.PHISH_BEACON = {
    endpoint:    "${cfg.beacon_url.split("?")[0]}",
    tenantId:    "${cfg.tenant_id}",
    token:       "${tokenForSnippet}",
    campaignRef: "{{.CampaignId}}",
    email:       "{{.Email}}"
  };
</script>
<script src="beacon.js" defer></script>`;

  const Secret = ({ label, field, set }) => (
    <div className="int-row">
      <div>
        <div className="int-label">{label}</div>
        <div className={`int-status ${set ? "ok" : "off"}`}>
          {set ? "● configured" : "○ not set"}
        </div>
        {revealed[field] && (
          <div className="int-reveal">
            <code>{revealed[field]}</code>
            <Copy text={revealed[field]} />
            <span className="faint"> - copy now; not shown again</span>
          </div>
        )}
      </div>
      {isAdmin && (
        <button className="btn-primary btn-sm" disabled={busy === field}
                onClick={() => rotate(field)}>
          {busy === field ? "..." : set ? "Rotate" : "Generate"}
        </button>
      )}
    </div>
  );

  return (
    <div className="fade-in int-wrap">
      <StatusPanel tenantId={tenantId} />
      <DirectoryPanel tenantId={tenantId} role={role} />
      <GoPhishSyncPanel tenantId={tenantId} role={role} />
      <GoPhishControlPanel tenantId={tenantId} role={role} />
      <div className="panel">
        <div className="panel-head"><h2>GoPhish webhook</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            Point your GoPhish webhook here to feed real campaign events (opened / clicked /
            submitted / reported) into the scoring pipeline. Set the secret below as the
            webhook's signing key.
          </p>
          <div className="int-url">
            <code>{cfg.webhook_url}</code><Copy text={cfg.webhook_url} />
          </div>
          <Secret label="Webhook signing secret" field="webhook_secret" set={cfg.webhook_secret_set} />
        </div>
      </div>

      <div className="panel">
        <div className="panel-head"><h2>Landing-page beacon</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            The beacon adds the richer signals GoPhish can't see - dwell time, credential-field
            focus, and typing-without-submitting. It sends <strong>metadata only</strong>; it never
            reads or transmits what a person types. Host <code>beacon.js</code> (in the repo under
            <code> instrumentation/</code>) on your landing page and add this snippet:
          </p>
          <div className="int-url">
            <code>{cfg.beacon_url}</code><Copy text={cfg.beacon_url} />
          </div>
          <Secret label="Beacon ingest token" field="ingest_token" set={cfg.ingest_token_set} />
          <div className="int-snippet">
            <div className="int-snippet-head">
              <span className="int-label">Landing-page snippet</span>
              <Copy text={snippet} />
            </div>
            <pre>{snippet}</pre>
            <div className="faint">
              GoPhish substitutes <code>{"{{.Email}}"}</code> and <code>{"{{.CampaignId}}"}</code> per
              recipient. <code>campaignRef</code> must match the campaign's <code>external_ref</code>
              (link it under Manage -> Campaigns).
              {!revealed.ingest_token && cfg.ingest_token_set &&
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
          <Secret label="Portal service token" field="portal_service_token"
                  set={cfg.portal_service_token_set} />
        </div>
      </div>
    </div>
  );
}
