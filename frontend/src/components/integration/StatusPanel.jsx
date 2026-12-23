import React, { useCallback, useEffect, useState } from "react";
import {
  getIntegrationStatus,
} from "../../api.js";
import { Icon } from "../icons.jsx";
import { timeAgo } from "./util.jsx";
import { useLatest } from "../../hooks.js";

export default function StatusPanel({ tenantId }) {
  const [st, setSt] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const latest = useLatest();

  const load = useCallback(() => {
    setBusy(true);
    setErr("");                       // each read starts clean: the same error again is said again
    const current = latest();
    getIntegrationStatus(tenantId)
      .then((s) => { if (current()) { setSt(s); setErr(""); } })
      .catch((e) => current() && setErr(e.message))
      .finally(() => current() && setBusy(false));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const anyTraffic = st && st.sources.some((s) => s.total_events > 0);

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Connection status</h2>
        <div className="section-actions">
          {/* busy: aria-disabled, never disabled - it keeps the keyboard focus (RA15); a press meanwhile is refused */}
          <button className="btn btn-xs" onClick={() => { if (!busy) load(); }} aria-disabled={busy || undefined}>
            {busy ? "Refreshing..." : <><Icon name="recompute" />Refresh</>}
          </button>
        </div>
      </div>
      <div className="panel-body">
        {/* a live region present from the start: an error that appears in it is said (RA15) */}
        <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>
        {/* a first read that failed is said above (its alert), with Refresh to ask again - never "Checking..." for
            ever (O4b: an answer of another shape is a failed read) */}
        {!st ? (
          !err && <div className="center-msg"><span className="spinner" />Checking...</div>
        ) : (
          <>
            <p className="faint int-intro">
              {anyTraffic
                ? "Live view of simulation event metadata reaching the scoring pipeline."
                : "No simulation events have arrived yet. Once GoPhish or the landing beacon posts here, traffic shows up below."}
            </p>
            <div className="status-grid">
              {st.sources.map((s) => (
                <div key={s.source} className={`status-card ${s.total_events ? "live" : "idle"}`}>
                  <div className="status-head">
                    <span className={`dot ${s.total_events ? "on" : "off"}`} />
                    <span className="status-name">{s.source === "gophish" ? "GoPhish webhook" : "Landing beacon"}</span>
                  </div>
                  <div className="status-big">{s.total_events}</div>
                  <div className="faint status-sub">events total - {s.events_24h} in last 24h</div>
                  {/* what is stored is counted: a visit that only makes a known stay longer adds no event (N3669) */}
                  <div className="faint status-sub">last new: {timeAgo(s.last_event_at)}</div>
                  {s.source === "beacon" && s.total_events > 0 && (
                    <div className="faint status-sub">A repeat visit may add no event: each signal is kept once for a
                      person and campaign, and a longer stay usually replaces the shorter one.</div>
                  )}
                  {!!Object.keys(s.event_types || {}).length && (
                    <div className="status-types">
                      {Object.entries(s.event_types).map(([t, n]) => (
                        <span key={t} className="chip">{t.replace(/_/g, " ")} {n}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div className="faint status-foot">
              {st.linked_campaigns} of {st.total_campaigns} campaigns linked to a GoPhish id.
              {st.total_campaigns > 0 && st.linked_campaigns === 0 &&
                " Link a campaign under Campaigns so inbound events can be matched."}
              {/* a local run's own sends, landing page and inbox, and a service token's events, count here too */}
              {st.other_events > 0 &&
                ` ${st.other_events} other event${st.other_events === 1 ? "" : "s"} came neither from GoPhish nor `
                + "from the landing beacon (a local run, the events API or a CSV import, or sample data)."}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
