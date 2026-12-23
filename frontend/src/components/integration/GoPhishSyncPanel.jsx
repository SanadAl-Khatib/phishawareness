import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  UNREAD_CHANGE, getGoPhishStatus, setGoPhishConfig, listGoPhishCampaigns, syncGoPhish, gpComplete, gpDelete,
} from "../../api.js";
import { STORED_SECRET, focusIsStill, useLatest, useTypedSecret } from "../../hooks.js";
import { Icon } from "../icons.jsx";
import ScrollBox from "../ScrollBox.jsx";
import { notSyncedSaid } from "./util.jsx";

// the other reason why a campaign is not synced: its answer too large, or refused (N3966)
const GIVEN_NONE = ", or GoPhish could not give the campaign";

export default function GoPhishSyncPanel({ tenantId, role }) {
  const ids = useId();            // each label tied to its field (O1)
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [st, setSt] = useState(null);
  const [camps, setCamps] = useState(null);
  const [baseUrl, setBaseUrl] = useState("");
  // The field shows the URL in use, which may be the server-wide one; only a
  // URL the admin typed is saved as this organisation's own.
  const [urlEdited, setUrlEdited] = useState(false);
  const apiKey = useTypedSecret();        // in its field alone, never in the page's HTML (N3536)
  const [verifyTls, setVerifyTls] = useState(null); // null = inherit server default
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  const message = useRef(null);       // the status region: the focus lands here when the row used is gone
  const latest = useLatest();

  const loadStatus = useCallback(() => {
    const current = latest();
    getGoPhishStatus(tenantId)
      .then((s) => {
        if (!current()) return;
        setSt(s);
        if (s.base_url) setBaseUrl(s.base_url);
        setVerifyTls(s.verify_tls_override ?? null);
      })
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { loadStatus(); }, [loadStatus]);

  // only an http(s) URL becomes a link (audit L3); the backend checks the
  // scheme on save, and this keeps any other stored value from being one
  const gpBase = st && /^https?:\/\//i.test(st.base_url || "") ? st.base_url.replace(/\/$/, "") : "";

  // Busy controls are aria-disabled, never disabled - a disabled button drops the keyboard focus (RA15, FX9's
  // rule): each handler refuses while any of the panel's work is on its way.
  const saveConfig = async () => {
    if (busy) return;
    setBusy("save"); setErr(""); setMsg("");
    try {
      const body = { verify_tls: verifyTls };
      const key = apiKey.read();
      // a key goes with the address it was typed for: somebody else may have saved another one meanwhile (N3986).
      // With no address of the organisation's own - none is shown, or the server's, which must not become the
      // organisation's - it goes with "none of its own" (N4044)
      if (urlEdited) body.base_url = baseUrl;
      else if (key && st) body.base_url = st.source === "server" || !st.base_url ? "" : baseUrl;
      if (key) body.api_key = key;
      const s = await setGoPhishConfig(tenantId, body);
      setSt(s); apiKey.empty(); setUrlEdited(false); setVerifyTls(s.verify_tls_override ?? null);
      setMsg(s.reachable
        ? `Connected - ${s.campaign_count} campaign(s) visible.`
        : (s.error || "Saved, but GoPhish isn't reachable."));
    } catch (e) {
      // saved, its answer unread (C-4, N1131): said where "Saved" is, with what to do to see the connection - the key
      // typed is saved, and not held on screen
      if (e.code === UNREAD_CHANGE) {
        apiKey.empty(); setUrlEdited(false);
        setMsg(e.message);
      } else setErr(e.message);
    } finally { setBusy(""); }
  };

  const test = async () => {
    if (busy) return;
    setBusy("test"); setErr(""); setMsg("");
    try { const s = await getGoPhishStatus(tenantId); setSt(s);
      setMsg(s.reachable ? `Reachable - ${s.campaign_count} campaign(s).` : (s.error || "Not reachable."));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const loadCampaigns = async () => {
    if (busy) return;
    setBusy("camps"); setErr("");
    try { setCamps(await listGoPhishCampaigns(tenantId)); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  // What a sync did - and what it could not (N1816): a recipient left out of its campaign, or a campaign not synced,
  // because GoPhish sent a text of theirs that holds a NUL character. Said in the line that says the sync's result,
  // which stays - how many of each, why, and where to look; nothing new when none was left (or an older server says
  // nothing of it). Campaigns whose date it corrected are said the same way: the next Recompute moves scores (N3856);
  // so are those that kept theirs (N3862), and the people it did not bring back (N3860) - both N3883 -, and the
  // campaigns whose number is another one's in a GoPhish that was set up anew (N3960).
  const doSync = async () => {
    if (busy) return;
    setBusy("sync"); setErr(""); setMsg("");
    try {
      try {
        const r = await syncGoPhish(tenantId);
        const synced = `Synced ${r.campaigns_synced} campaign(s): ${r.events_ingested} new event(s) ingested, ${r.skipped_existing} already known.`;
        const left = notSyncedSaid([[r.recipients_not_synced, "recipient(s)"], [r.campaigns_not_synced, "campaign(s)"]],
                                   "GoPhish", r.campaigns_not_synced > 0 ? GIVEN_NONE : "");
        const redated = r.campaigns_redated > 0
          && `${r.campaigns_redated} campaign(s) now have the date of their launch in GoPhish - recompute to bring the scores up to date.`;
        const moved = r.campaigns_unlinked > 0
          && `${r.campaigns_unlinked} campaign(s) lost their GoPhish number: in GoPhish it belongs to another campaign now, which has a record of its own here. The server log says which.`;
        const kept = r.campaigns_date_kept > 0
          && `${r.campaigns_date_kept} campaign(s) kept their date, because they have results from before GoPhish launched the campaign of their number. That is right for one that had another number before. If GoPhish was set up anew, docs/GoPhish_Integration.md, section 4, says what to do. The server log says which.`;
        const removed = r.recipients_removed > 0
          && `${r.recipients_removed} recipient(s) left out: they were removed from the roster.`;
        setMsg([synced, redated, moved, kept, removed, left].filter(Boolean).join(" "));
      } catch (e) {
        // made, its answer unread (C-4, N1131): said as made where the result is said - and, as after any sync, the
        // campaigns are read again
        if (e.code !== UNREAD_CHANGE) throw e;
        setMsg(e.message);
      }
      setCamps(await listGoPhishCampaigns(tenantId));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const doComplete = async (id) => {
    if (busy) return;
    if (!window.confirm(`Mark GoPhish campaign #${id} complete?`)) return;
    setBusy("c" + id); setErr(""); setMsg("");
    try {
      await gpComplete(tenantId, id);
      setMsg(`Campaign #${id} completed.`);
      setCamps(await listGoPhishCampaigns(tenantId));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };
  const doDelete = async (id) => {
    if (busy) return;
    if (!window.confirm(`Delete GoPhish campaign #${id}? This removes it in GoPhish too.`)) return;
    const from = document.activeElement;
    setBusy("d" + id); setErr(""); setMsg("");
    try {
      await gpDelete(tenantId, id);
      setMsg(`Campaign #${id} deleted.`);
      setCamps(await listGoPhishCampaigns(tenantId));
      if (focusIsStill(from)) message.current?.focus();      // its row is gone: the line that says so
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };
  const wait = busy ? true : undefined;     // every control of the panel while one of its requests is on its way

  return (
    <div className="panel">
      <div className="panel-head">
        <h3>GoPhish sync</h3>
        <div className="section-actions">
          <button className="btn btn-xs" onClick={test} aria-disabled={wait}>{busy === "test" ? "Testing..." : "Test"}</button>
          <button className="btn btn-xs" onClick={loadCampaigns} aria-disabled={wait}>{busy === "camps" ? "Loading..." : "Campaigns"}</button>
          {isAdmin && <button className="btn btn-xs" onClick={doSync} aria-disabled={wait}>{busy === "sync" ? "Syncing..." : <><Icon name="recompute" />Sync now</>}</button>}
        </div>
      </div>
      <div className="panel-body">
        <p className="faint int-intro">
          Pulls GoPhish campaigns and results into this console so you monitor and score everything
          in one place. To build groups and launch campaigns, use <strong>GoPhish campaign
          control</strong> below - the email templates and landing pages themselves stay authored
          in GoPhish (this console selects and uses them).
        </p>
        {/* live regions present from the start: what appears in them is said (RA15) */}
        <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>
        <div role="status" ref={message} tabIndex={-1} className={msg ? "banner" : undefined}>{msg}</div>
        {st && (
          <div className={`int-status ${st.reachable ? "ok" : "off"}`} style={{ marginBottom: 12 }}>
            <span aria-hidden="true">{st.reachable ? "● " : "○ "}</span>
            {st.reachable
              ? `connected to ${st.base_url} - ${st.campaign_count} campaign(s)`
              : st.configured ? `configured but not reachable${st.error ? ": " + st.error : ""}`
              : `not configured${st.error ? ": " + st.error : ""}`}
            {st.source === "server" ? " (server-wide connection)" : ""}
            {" - TLS "}{st.verify_tls ? "verified" : "not verified"}
            {st.verify_tls_override === null || st.verify_tls_override === undefined
              ? " (server default)" : " (tenant override)"}
          </div>
        )}
        {isAdmin && (
          <div className="gp-config">
            <label className="int-label" htmlFor={`${ids}-1`}>GoPhish admin URL</label>
            <input id={`${ids}-1`} className="input" value={baseUrl} onChange={(e) => { setBaseUrl(e.target.value); setUrlEdited(true); }} placeholder="https://127.0.0.1:3333" />
            <label className="int-label" htmlFor={`${ids}-2`}>API key {st && st.api_key_set && <span className="faint">(set - leave blank to keep)</span>}</label>
            <input id={`${ids}-2`} className="input" ref={apiKey.ref} {...STORED_SECRET}
                   placeholder={st && st.api_key_set ? "-------- (unchanged)" : "paste GoPhish API key"} />
            <label className="int-label" htmlFor={`${ids}-3`}>TLS certificate verification</label>
            <select id={`${ids}-3`} className="input" value={verifyTls === null ? "" : String(verifyTls)}
                    onChange={(e) => setVerifyTls(e.target.value === "" ? null : e.target.value === "true")}>
              <option value="">Use server default</option>
              <option value="true">Verify (recommended for production)</option>
              <option value="false">Skip verification (self-signed cert)</option>
            </select>
            <div style={{ marginTop: 8 }}>
              <button className="btn-primary btn-sm" onClick={saveConfig} aria-disabled={wait}>{busy === "save" ? "Saving..." : "Save & connect"}</button>
            </div>
            <div className="faint" style={{ marginTop: 6 }}>
              API key stored write-only, never shown again. Find it in {"GoPhish -> Settings -> API key"}.
              GoPhish ships a self-signed admin cert by default - only skip verification if you know
              this tenant's GoPhish server uses one; verify against a real certificate in production.
            </div>
          </div>
        )}
        {camps && (
          // the table scrolls in a box the keyboard reaches, named by its own words (T1)
          <ScrollBox style={{ marginTop: 14 }} label="GoPhish campaigns">
            {camps.length === 0 ? <div className="faint">No GoPhish campaigns found.</div> : (
              <table className="table">
                <thead>
                  <tr><th>#</th><th>Campaign</th><th>Status</th><th>Opened</th><th>Clicked</th><th>Submitted</th><th>Linked</th><th><span className="sr-only">Actions</span></th></tr>
                </thead>
                <tbody>
                  {camps.map((c) => (
                    <tr key={c.id}>
                      {/* the row's header: it describes the row's Open, Complete and Delete (A-16) */}
                      <td>{c.id}</td><th scope="row" className="name" id={`${ids}-gp-${c.id}`}>{c.name}</th>
                      <td>{c.status}</td>
                      <td>{(c.stats && c.stats.opened) || 0}</td>
                      <td>{(c.stats && c.stats.clicked) || 0}</td>
                      <td>{(c.stats && c.stats.submitted) || 0}</td>
                      <td>{c.linked ? <span className="chip">linked</span>
                        : <span className="faint" id={`${ids}-why-${c.id}`}>not linked - sync first</span>}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {gpBase && <a className="btn-ghost btn-sm" href={`${gpBase}/campaigns/${c.id}`} target="_blank" rel="noreferrer"
                                     aria-describedby={`${ids}-gp-${c.id}`}>Open<span aria-hidden="true"> ↗</span></a>}
                        {/* only campaigns linked to this organisation can be completed or deleted from here */}
                        {/* why they are disabled, in the row's own words - a tooltip alone is never heard (O1) */}
                        {isAdmin && <button className="btn-ghost btn-sm" disabled={!c.linked} aria-disabled={wait}
                                            aria-describedby={`${ids}-gp-${c.id}${c.linked ? "" : ` ${ids}-why-${c.id}`}`}
                                            onClick={() => doComplete(c.id)}>
                          {busy === "c" + c.id ? "Completing..." : "Complete"}</button>}
                        {isAdmin && <button className="btn-ghost btn-sm" disabled={!c.linked} aria-disabled={wait}
                                            aria-describedby={`${ids}-gp-${c.id}${c.linked ? "" : ` ${ids}-why-${c.id}`}`}
                                            onClick={() => doDelete(c.id)}>
                          {busy === "d" + c.id ? "Deleting..." : "Delete"}</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </ScrollBox>
        )}
      </div>
    </div>
  );
}
