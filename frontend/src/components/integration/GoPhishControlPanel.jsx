import React, { useState } from "react";
import {
  gpTemplates, gpPages, gpSmtp, gpGroups, gpGroupFromRoster, gpLaunch,
} from "../../api.js";

export default function GoPhishControlPanel({ tenantId, role }) {
  const canControl = role === "org_admin" || role === "super_admin" || role === "operator";
  const [tpls, setTpls] = useState(null);
  const [pages, setPages] = useState(null);
  const [smtps, setSmtps] = useState(null);
  const [groups, setGroups] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState("");
  const [groupName, setGroupName] = useState("All Staff");
  const [dept, setDept] = useState("");
  const [f, setF] = useState({
    name: "", template: "", page: "", smtp: "", group: "", url: "",
    tier: 2, attack_vector: "credential_harvest", launch_date: "", authorized: false,
  });
  const upd = (k, v) => setF((s) => ({ ...s, [k]: v }));

  const loadAll = async () => {
    setBusy("load"); setErr(""); setMsg("");
    try {
      const [t, p, s, g] = await Promise.all([
        gpTemplates(tenantId), gpPages(tenantId), gpSmtp(tenantId), gpGroups(tenantId)]);
      setTpls(t); setPages(p); setSmtps(s); setGroups(g);
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const pushGroup = async () => {
    setBusy("group"); setErr(""); setMsg("");
    try {
      const r = await gpGroupFromRoster(tenantId, { name: groupName, department: dept || null });
      setMsg(`Group "${r.name}" pushed with ${r.targets} target(s).`);
      setGroups(await gpGroups(tenantId));
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  const chosenPage = pages && pages.find((p) => p.name === f.page);
  const pwCapture = chosenPage && chosenPage.capture_passwords;

  const launch = async () => {
    if (!f.name || !f.template || !f.page || !f.smtp || !f.group || !f.url) {
      setErr("Fill name, template, landing page, sending profile, group and URL."); return;
    }
    if (!f.authorized) { setErr("Confirm this simulation is authorized before launching."); return; }
    setBusy("launch"); setErr(""); setMsg("");
    try {
      const body = { ...f };
      if (!body.launch_date) delete body.launch_date;
      const r = await gpLaunch(tenantId, body);
      setMsg(`Launched - GoPhish #${r.gophish_id}, linked to scoring.${r.warning ? " Warning: " + r.warning : ""}`);
    } catch (e) { setErr(e.message); } finally { setBusy(""); }
  };

  if (!canControl) return null;
  const grid = { display: "grid", gridTemplateColumns: "1fr 1fr", gap: "4px 12px" };

  return (
    <div className="panel">
      <div className="panel-head">
        <h2>GoPhish campaign control</h2>
        <div className="section-actions">
          <button className="btn btn-xs" onClick={loadAll} disabled={!!busy}>{busy === "load" ? "..." : "Load content"}</button>
        </div>
      </div>
      <div className="panel-body">
        <p className="faint int-intro">
          Run the whole campaign lifecycle from here: build target groups from your roster and
          launch or schedule campaigns. The email templates and landing pages are the ones you
          authored <strong>in GoPhish</strong> - this console selects and uses them, it doesn't
          create or clone them. Launches are authorization-gated and audit-logged.
        </p>
        {err && <div className="banner banner-error">{err}</div>}
        {msg && <div className="banner">{msg}</div>}

        <div className="gp-config" style={{ marginBottom: 16 }}>
          <div className="int-label">Build a target group from the roster</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 4 }}>
            <input className="input" style={{ flex: "1 1 160px" }} value={groupName}
                   onChange={(e) => setGroupName(e.target.value)} placeholder="Group name" />
            <input className="input" style={{ flex: "1 1 160px" }} value={dept}
                   onChange={(e) => setDept(e.target.value)} placeholder="Department (blank = everyone)" />
            <button className="btn-primary btn-sm" onClick={pushGroup} disabled={!!busy}>{busy === "group" ? "..." : "Push group"}</button>
          </div>
        </div>

        <div className="gp-config">
          <div className="int-label">Launch a campaign</div>
          <input className="input" value={f.name} onChange={(e) => upd("name", e.target.value)} placeholder="Campaign name" />
          <div style={grid}>
            <div>
              <label className="int-label">Email template</label>
              <select className="input" value={f.template} onChange={(e) => upd("template", e.target.value)}>
                <option value="">- choose -</option>
                {(tpls || []).map((t) => <option key={t.id} value={t.name}>{t.name}</option>)}
              </select>
            </div>
            <div>
              <label className="int-label">Landing page</label>
              <select className="input" value={f.page} onChange={(e) => upd("page", e.target.value)}>
                <option value="">- choose -</option>
                {(pages || []).map((p) => <option key={p.id} value={p.name}>{p.name}{p.capture_passwords ? " (captures passwords)" : ""}</option>)}
              </select>
            </div>
            <div>
              <label className="int-label">Sending profile</label>
              <select className="input" value={f.smtp} onChange={(e) => upd("smtp", e.target.value)}>
                <option value="">- choose -</option>
                {(smtps || []).map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
              </select>
            </div>
            <div>
              <label className="int-label">Target group</label>
              <select className="input" value={f.group} onChange={(e) => upd("group", e.target.value)}>
                <option value="">- choose -</option>
                {(groups || []).map((g) => <option key={g.id} value={g.name}>{g.name} ({g.targets})</option>)}
              </select>
            </div>
            <div>
              <label className="int-label">Phishing URL</label>
              <input className="input" value={f.url} onChange={(e) => upd("url", e.target.value)} placeholder="http://sim.yourdomain/..." />
            </div>
            <div>
              <label className="int-label">Difficulty tier (scoring)</label>
              <select className="input" value={f.tier} onChange={(e) => upd("tier", parseInt(e.target.value))}>
                <option value={1}>Tier 1 - low</option><option value={2}>Tier 2 - moderate</option><option value={3}>Tier 3 - targeted</option>
              </select>
            </div>
            <div>
              <label className="int-label">Vector</label>
              <select className="input" value={f.attack_vector} onChange={(e) => upd("attack_vector", e.target.value)}>
                <option value="credential_harvest">credential_harvest</option>
                <option value="link_only">link_only</option>
                <option value="attachment_download">attachment_download</option>
                <option value="chatbot">chatbot</option>
              </select>
            </div>
            <div>
              <label className="int-label">Launch date (blank = now)</label>
              <input className="input" type="datetime-local"
                     onChange={(e) => upd("launch_date", e.target.value ? new Date(e.target.value).toISOString() : "")} />
            </div>
          </div>
          {pwCapture && (
            <div className="banner banner-error" style={{ marginTop: 10 }}>
              Warning: the selected landing page captures <strong>passwords</strong> in GoPhish. Best practice
              for awareness testing is to disable password capture - this platform never receives or
              stores those values.
            </div>
          )}
          <label style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 10 }}>
            <input type="checkbox" checked={f.authorized} onChange={(e) => upd("authorized", e.target.checked)} />
            <span>I confirm this phishing simulation is authorized for these recipients.</span>
          </label>
          <div style={{ marginTop: 10 }}>
            <button className="btn-primary btn-sm" onClick={launch} disabled={!!busy || !f.authorized}>{busy === "launch" ? "..." : "Launch campaign"}</button>
          </div>
          <div className="faint" style={{ marginTop: 6 }}>
            Templates and landing pages come from GoPhish. Use "Load content" to refresh the lists.
          </div>
        </div>
      </div>
    </div>
  );
}
