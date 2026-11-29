import React, { useCallback, useEffect, useId, useState } from "react";
import {
  getGoPhishStatus, setGoPhishConfig, listGoPhishCampaigns, syncGoPhish, gpComplete, gpDelete,
} from "../../api.js";
import { useLatest } from "../../hooks.js";
import { Icon } from "../icons.jsx";

export default function GoPhishSyncPanel({ tenantId, role }) {
  const ids = useId();            // each label tied to its field (O1)
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [st, setSt] = useState(null);
  const [camps, setCamps] = useState(null);
  const [baseUrl, setBaseUrl] = useState("");
  // The field shows the URL in use, which may be the server-wide one; only a
  // URL the admin typed is saved as this organisation's own.
  const [urlEdited, setUrlEdited] = useState(false);
  const [apiKey, setApiKey] = useState("");
  const [verifyTls, setVerifyTls] = useState(null); // null = inherit server default
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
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

  const saveConfig = async () => {
    setBusy("save"); setErr(""); setMsg("");
    try {
      const body = { verify_tls: verifyTls };
      if (urlEdited) body.base_url = baseUrl;
      if (apiKey) body.api_key = apiKey;
      const s = await setGoPhishConfig(tenantId, body);
      setSt(s); setApiKey(""); setUrlEdited(false); setVerifyTls(s.verify_tls_override ?? null);
      setMsg(s.reachable
        ? `Connected - ${s.campaign_count} campaign(s) visible.`
        : (s.error || "Saved, but GoPhish isn't reachable."));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const test = async () => {
    setBusy("test"); setErr(""); setMsg("");
    try { const s = await getGoPhishStatus(tenantId); setSt(s);
      setMsg(s.reachable ? `Reachable - ${s.campaign_count} campaign(s).` : (s.error || "Not reachable."));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const loadCampaigns = async () => {
    setBusy("camps"); setErr("");
    try { setCamps(await listGoPhishCampaigns(tenantId)); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const doSync = async () => {
    setBusy("sync"); setErr(""); setMsg("");
    try {
      const r = await syncGoPhish(tenantId);
      setMsg(`Synced ${r.campaigns_synced} campaign(s): ${r.events_ingested} new event(s) ingested, ${r.skipped_existing} already known.`);
      await loadCampaigns();
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const doComplete = async (id) => {
    if (!window.confirm(`Mark GoPhish campaign #${id} complete?`)) return;
    setBusy("c" + id); setErr(""); setMsg("");
    try { await gpComplete(tenantId, id); setMsg(`Campaign #${id} completed.`); await loadCampaigns(); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };
  const doDelete = async (id) => {
    if (!window.confirm(`Delete GoPhish campaign #${id}? This removes it in GoPhish too.`)) return;
    setBusy("d" + id); setErr(""); setMsg("");
    try { await gpDelete(tenantId, id); setMsg(`Campaign #${id} deleted.`); await loadCampaigns(); }
    catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>GoPhish sync</h2>
        <div className="section-actions">
          <button className="btn btn-xs" onClick={test} disabled={!!busy}>{busy === "test" ? "..." : "Test"}</button>
          <button className="btn btn-xs" onClick={loadCampaigns} disabled={!!busy}>{busy === "camps" ? "..." : "Campaigns"}</button>
          {isAdmin && <button className="btn btn-xs" onClick={doSync} disabled={!!busy}>{busy === "sync" ? "..." : <><Icon name="recompute" />Sync now</>}</button>}
        </div>
      </div>
      <div className="panel-body">
        <p className="faint int-intro">
          Pulls GoPhish campaigns and results into this console so you monitor and score everything
          in one place. To build groups and launch campaigns, use <strong>GoPhish campaign
          control</strong> below - the email templates and landing pages themselves stay authored
          in GoPhish (this console selects and uses them).
        </p>
        {err && <div className="banner banner-error">{err}</div>}
        {msg && <div className="banner">{msg}</div>}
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
            <input id={`${ids}-2`} className="input" type="password" value={apiKey} onChange={(e) => setApiKey(e.target.value)}
                   placeholder={st && st.api_key_set ? "-------- (unchanged)" : "paste GoPhish API key"} />
            <label className="int-label" htmlFor={`${ids}-3`}>TLS certificate verification</label>
            <select id={`${ids}-3`} className="input" value={verifyTls === null ? "" : String(verifyTls)}
                    onChange={(e) => setVerifyTls(e.target.value === "" ? null : e.target.value === "true")}>
              <option value="">Use server default</option>
              <option value="true">Verify (recommended for production)</option>
              <option value="false">Skip verification (self-signed cert)</option>
            </select>
            <div style={{ marginTop: 8 }}>
              <button className="btn-primary btn-sm" onClick={saveConfig} disabled={!!busy}>{busy === "save" ? "..." : "Save & connect"}</button>
            </div>
            <div className="faint" style={{ marginTop: 6 }}>
              API key stored write-only, never shown again. Find it in {"GoPhish -> Settings -> API key"}.
              GoPhish ships a self-signed admin cert by default - only skip verification if you know
              this tenant's GoPhish server uses one; verify against a real certificate in production.
            </div>
          </div>
        )}
        {camps && (
          <div className="scroll-x" style={{ marginTop: 14 }}>
            {camps.length === 0 ? <div className="faint">No GoPhish campaigns found.</div> : (
              <table className="table">
                <thead>
                  <tr><th>#</th><th>Campaign</th><th>Status</th><th>Opened</th><th>Clicked</th><th>Submitted</th><th>Linked</th><th><span className="sr-only">Actions</span></th></tr>
                </thead>
                <tbody>
                  {camps.map((c) => (
                    <tr key={c.id}>
                      <td>{c.id}</td><td>{c.name}</td><td>{c.status}</td>
                      <td>{(c.stats && c.stats.opened) || 0}</td>
                      <td>{(c.stats && c.stats.clicked) || 0}</td>
                      <td>{(c.stats && c.stats.submitted) || 0}</td>
                      <td>{c.linked ? <span className="chip">linked</span>
                        : <span className="faint" id={`${ids}-why-${c.id}`}>not linked - sync first</span>}</td>
                      <td style={{ whiteSpace: "nowrap" }}>
                        {gpBase && <a className="btn-ghost btn-sm" href={`${gpBase}/campaigns/${c.id}`} target="_blank" rel="noreferrer">Open<span aria-hidden="true"> ↗</span></a>}
                        {/* only campaigns linked to this organisation can be completed or deleted from here */}
                        {/* why they are disabled, in the row's own words - a tooltip alone is never heard (O1) */}
                        {isAdmin && <button className="btn-ghost btn-sm" disabled={!!busy || !c.linked}
                                            aria-describedby={c.linked ? undefined : `${ids}-why-${c.id}`}
                                            onClick={() => doComplete(c.id)}>Complete</button>}
                        {isAdmin && <button className="btn-ghost btn-sm" disabled={!!busy || !c.linked}
                                            aria-describedby={c.linked ? undefined : `${ids}-why-${c.id}`}
                                            onClick={() => doDelete(c.id)}>Delete</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
