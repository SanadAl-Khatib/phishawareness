import React, { useCallback, useEffect, useId, useState } from "react";
import {
  UNREAD_CHANGE, getEntraStatus, setEntraConfig, previewEntra, syncEntra, getLdapStatus, setLdapConfig, previewLdap,
  syncLdap,
} from "../../api.js";
import { STORED_SECRET, useLatest, useTypedSecret } from "../../hooks.js";
import ScrollBox from "../ScrollBox.jsx";
import { notSyncedSaid } from "./util.jsx";

export default function DirectoryPanel({ tenantId, role }) {
  const ids = useId();            // each label tied to its field (O1)
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [source, setSource] = useState("entra");
  const [st, setSt] = useState(null);
  const [tenant, setTenant] = useState("");
  const [clientId, setClientId] = useState("");
  const secret = useTypedSecret();        // each in its field alone, never in the page's HTML (N3536)
  const [uri, setUri] = useState("");
  const [bindDn, setBindDn] = useState("");
  const bindPw = useTypedSecret();
  const [baseDn, setBaseDn] = useState("");
  const [filter, setFilter] = useState("");
  const [preview, setPreview] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  const latest = useLatest();

  const load = useCallback((src) => {
    setErr(""); setMsg(""); setPreview(null); setSt(null);
    const current = latest();
    const getter = src === "ldap" ? getLdapStatus : getEntraStatus;
    getter(tenantId).then((s) => {
      // switching Entra <-> LDAP quickly: only the source now shown counts
      if (!current()) return;
      setSt(s);
      // The server-wide connection's details stay out of the form: saving
      // them back would make an incomplete copy this organisation "owns".
      if (s.source === "server") return;
      if (src === "entra" && s.entra_tenant_id) setTenant(s.entra_tenant_id);
      if (src === "ldap") {
        if (s.ldap_uri) setUri(s.ldap_uri);
        if (s.ldap_base_dn) setBaseDn(s.ldap_base_dn);
        if (s.ldap_bind_dn) setBindDn(s.ldap_bind_dn);
        if (s.ldap_user_filter) setFilter(s.ldap_user_filter);
      }
    }).catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => load(source), [load, source]);
  // With the server-wide connection in use, "set" describes the server's
  // credentials, not this organisation's: saving here creates its own
  // connection, which must be complete (all or nothing).
  const usingServer = !!st && st.source === "server";
  const ownSet = (flag) => !!st && !usingServer && st[flag];
  const wait = busy ? true : undefined;     // every control of the panel while one of its requests is on its way

  // Busy controls are aria-disabled, never disabled - a disabled button drops the keyboard focus (RA15, FX9's
  // rule): each handler refuses while any of the panel's work is on its way.
  const save = async () => {
    if (busy) return;
    setBusy("save"); setErr(""); setMsg("");
    try {
      if (source === "entra") {
        const body = {};
        if (tenant) body.tenant_id = tenant;
        if (clientId) body.client_id = clientId;
        const typed = secret.read();
        if (typed) body.client_secret = typed;
        await setEntraConfig(tenantId, body);
        secret.empty(); setClientId("");
        const s = await getEntraStatus(tenantId); setSt(s);
        setMsg(s.ok ? "Connected to Microsoft Graph." : (s.error || "Saved, but not reachable yet."));
      } else {
        const body = {};
        if (uri) body.uri = uri;
        if (bindDn) body.bind_dn = bindDn;
        const typed = bindPw.read();
        if (typed) body.bind_password = typed;
        if (baseDn) body.base_dn = baseDn;
        if (filter) body.user_filter = filter;
        await setLdapConfig(tenantId, body);
        bindPw.empty();
        const s = await getLdapStatus(tenantId); setSt(s);
        setMsg(s.ok ? "Bound to Active Directory." : (s.error || "Saved, but not reachable yet."));
      }
    } catch (e) {
      // saved, its answer unread: said where "Saved" is, and what was typed goes as after any save (F-c, TS-2; N1131)
      if (e.code === UNREAD_CHANGE) {
        if (source === "entra") { secret.empty(); setClientId(""); } else bindPw.empty();
        setMsg(e.message);
      } else setErr(e.message);
    } finally { setBusy(""); }
  };

  const doPreview = async () => {
    if (busy) return;
    setBusy("prev"); setErr(""); setMsg("");
    try {
      const r = source === "ldap" ? await previewLdap(tenantId) : await previewEntra(tenantId);
      setPreview(r.users);
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  // What an import did - and what it could not (N1816, N1827): a record passed over because a text of theirs holds a
  // NUL character, said with the GoPhish sync's words in the line that says the import's result, before the Recompute
  // it asks for; nothing new when there is none (or an older server says nothing of it). An answer that cannot be read
  // is said as made there (C-4, N1131); a refusal is the alert's
  const doSync = async () => {
    if (busy) return;
    if (!window.confirm("Import directory users into the employee roster now?")) return;
    setBusy("sync"); setErr(""); setMsg("");
    try {
      const r = source === "ldap" ? await syncLdap(tenantId) : await syncEntra(tenantId);
      const left = notSyncedSaid([[r.not_synced, "user(s)"]], "the directory");
      setMsg(`Imported: ${r.created} new, ${r.updated} updated, ${r.skipped} skipped (of ${r.total}).${left ? ` ${left}` : ""} Recompute to score new hires.`);
    } catch (e) {
      if (e.code === UNREAD_CHANGE) setMsg(e.message);
      else setErr(e.message);
    } finally { setBusy(""); }
  };

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>Directory sync</h2>
        <div className="section-actions">
          <button className="btn btn-xs" onClick={doPreview} aria-disabled={wait}>{busy === "prev" ? "Loading preview..." : "Preview"}</button>
          {isAdmin && <button className="btn btn-xs" onClick={doSync} aria-disabled={wait}>{busy === "sync" ? "Importing..." : <><span aria-hidden="true">↓ </span>Import users</>}</button>}
        </div>
      </div>
      <div className="panel-body">
        <div style={{ display: "flex", gap: 6, marginBottom: 10 }}>
          <button className={`btn btn-xs ${source === "entra" ? "btn-primary" : ""}`} aria-disabled={wait} onClick={() => { if (!busy) setSource("entra"); }}>Azure AD (Entra)</button>
          <button className={`btn btn-xs ${source === "ldap" ? "btn-primary" : ""}`} aria-disabled={wait} onClick={() => { if (!busy) setSource("ldap"); }}>On-prem AD (LDAP)</button>
        </div>
        <p className="faint int-intro">
          Pulls your people into the employee roster - name, email, department, title, office, and a
          seniority guess from job title. Reads directory <strong>metadata only</strong>; it never
          reads anyone's password.
        </p>
        {/* live regions present from the start: what appears in them is said (RA15) */}
        <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>
        <div role="status" className={msg ? "banner" : undefined}>{msg}</div>
        {st && (
          <div className={`int-status ${st.ok ? "ok" : "off"}`} style={{ marginBottom: 12 }}>
            <span aria-hidden="true">{st.ok ? "● " : "○ "}</span>
            {st.ok ? (source === "ldap" ? "bound - directory reachable" : "connected - directory reachable")
              : st.configured ? `configured but not reachable${st.error ? ": " + st.error : ""}`
              : `not configured${st.error ? ": " + st.error : ""}`}
            {st.source === "server" ? " (server-wide connection)" : ""}
          </div>
        )}
        {isAdmin && usingServer && (
          <div className="faint" style={{ marginBottom: 10 }}>
            This organisation uses the server-wide connection. Saving below creates its own
            connection instead - fill in every field.
          </div>
        )}
        {isAdmin && source === "entra" && (
          <div className="gp-config">
            <label className="int-label" htmlFor={`${ids}-1`}>Directory (tenant) ID or domain</label>
            <input id={`${ids}-1`} className="input" value={tenant} onChange={(e) => setTenant(e.target.value)} placeholder="contoso.onmicrosoft.com" />
            <label className="int-label" htmlFor={`${ids}-2`}>Application (client) ID</label>
            <input id={`${ids}-2`} className="input" value={clientId} onChange={(e) => setClientId(e.target.value)}
                   placeholder={ownSet("client_id_set") ? "---- (set - blank keeps)" : "app registration client id"} />
            <label className="int-label" htmlFor={`${ids}-3`}>Client secret {ownSet("client_secret_set") && <span className="faint">(set - leave blank to keep)</span>}</label>
            <input id={`${ids}-3`} className="input" type="password" ref={secret.ref} {...STORED_SECRET}
                   placeholder={ownSet("client_secret_set") ? "-------- (unchanged)" : "client secret value"} />
            <div style={{ marginTop: 8 }}>
              <button className="btn-primary btn-sm" onClick={save} aria-disabled={wait}>{busy === "save" ? "Saving..." : "Save & test"}</button>
            </div>
            <div className="faint" style={{ marginTop: 6 }}>
              Needs an Entra app registration with the <code>User.Read.All</code> (or{" "}
              <code>Directory.Read.All</code>) application permission, admin-consented. Stored write-only.
            </div>
          </div>
        )}
        {isAdmin && source === "ldap" && (
          <div className="gp-config">
            <label className="int-label" htmlFor={`${ids}-4`}>LDAP server URI</label>
            <input id={`${ids}-4`} className="input" value={uri} onChange={(e) => setUri(e.target.value)} placeholder="ldap://dc.corp.local:389  (or ldaps://...:636)" />
            <label className="int-label" htmlFor={`${ids}-5`}>Bind DN (read-only service account)</label>
            <input id={`${ids}-5`} className="input" value={bindDn} onChange={(e) => setBindDn(e.target.value)} placeholder="svc-directory@corp.local  or  CN=svc,OU=...,DC=corp,DC=local" />
            <label className="int-label" htmlFor={`${ids}-6`}>Bind password {ownSet("bind_password_set") && <span className="faint">(set - leave blank to keep)</span>}</label>
            <input id={`${ids}-6`} className="input" type="password" ref={bindPw.ref} {...STORED_SECRET}
                   placeholder={ownSet("bind_password_set") ? "-------- (unchanged)" : "service account password"} />
            <label className="int-label" htmlFor={`${ids}-7`}>Search base DN</label>
            <input id={`${ids}-7`} className="input" value={baseDn} onChange={(e) => setBaseDn(e.target.value)} placeholder="DC=corp,DC=local" />
            <label className="int-label" htmlFor={`${ids}-8`}>User filter <span className="faint">(optional)</span></label>
            <input id={`${ids}-8`} className="input" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="(&(objectClass=user)(objectCategory=person))" />
            <div style={{ marginTop: 8 }}>
              <button className="btn-primary btn-sm" onClick={save} aria-disabled={wait}>{busy === "save" ? "Saving..." : "Save & test"}</button>
            </div>
            <div className="faint" style={{ marginTop: 6 }}>
              Use a read-only service account, and prefer <code>ldaps://</code> in production. Reads
              directory metadata only; the bind password is stored write-only.
            </div>
          </div>
        )}
        {preview && (
          // the table scrolls in a box the keyboard reaches, named by its own words (T1)
          <ScrollBox style={{ marginTop: 14 }} labelledBy={`${ids}-preview`}>
            <div className="int-label" id={`${ids}-preview`}>Preview (first {preview.length})</div>
            {preview.length === 0 ? <div className="faint">No users returned.</div> : (
              <table className="table">
                <thead><tr><th>Name</th><th>Email</th><th>Dept</th><th>Title</th><th>Seniority</th></tr></thead>
                <tbody>
                  {preview.map((u) => (
                    <tr key={u.email}><td>{u.full_name}</td><td>{u.email}</td><td>{u.department}</td>
                      <td>{u.job_title}</td><td><span className="chip">{u.seniority_level}</span></td></tr>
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
