import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { listCampaigns, createCampaign, updateCampaign, deleteCampaign } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import EditCampaign, { VECTORS, vectorWords } from "./EditCampaign.jsx";
import ScrollBox from "./ScrollBox.jsx";
import { TIERS } from "./simulations/run.js";

const STATUSES = ["draft", "scheduled", "running", "completed", "halted"];

const blank = { name: "", tier: 1, attack_vector: "credential_harvest", external_ref: "" };

export default function ManageCampaigns({ tenantId }) {
  const ids = useId();            // each label tied to its field (FR1, RA4)
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");               // what just happened (the status region)
  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState("");     // "<action>:<campaign id>" in progress - one row action at a time
  const [pending, setPending] = useState(null);   // {id, status}: the status being saved, shown meanwhile
  const [editing, setEditing] = useState(null);   // the row whose tier and vector are being corrected
  const latest = useLatest();
  const heading = useRef(null);       // "Try again": the focus stays on the panel
  const toggle = useRef(null);        // "+ New campaign": the focus comes back here when the form closes
  const message = useRef(null);       // the status region: the focus lands here when the row used is gone

  const load = useCallback(() => {
    setErr("");
    const current = latest();
    return listCampaigns(tenantId)
      .then((r) => current() && setRows(r))
      .catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  // Busy controls are aria-disabled, never disabled - a disabled control drops the keyboard focus to the page body
  // (RA15, FX9's rule): each handler refuses while its work is on the way.
  async function submit() {
    if (busy) return;
    const from = document.activeElement;
    const { name } = form;
    setBusy(true);
    setErr(""); setOk("");
    try {
      await createCampaign(tenantId, { ...form, tier: Number(form.tier), external_ref: form.external_ref || null });
      setForm(blank);
      setShowForm(false);
      setOk(`Campaign "${name}" created.`);
      if (focusIsStill(from)) toggle.current?.focus();     // the form and its button are gone
      load();
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  // A status is saved when it is chosen. While it is on its way the select keeps the focus and shows it; a change
  // made meanwhile (arrowing a closed select) is refused, so what is shown is what is saved.
  async function setStatus(cid, status) {
    if (rowBusy) return;
    setRowBusy(`status:${cid}`); setPending({ id: cid, status }); setErr(""); setOk("");
    try { await updateCampaign(tenantId, cid, { status }); await load(); }
    catch (e) { setErr(e.message); } finally { setRowBusy(""); setPending(null); }
  }
  function edit(campaign) {
    if (rowBusy) return;
    setErr(""); setOk("");
    setEditing(campaign);
  }
  // Saved: the dialog goes, and the focus is back on the row's button. The row has what was sent at once, should the
  // list not be read again; no row action starts before it is. Nothing sent (`change` is empty): read again all the same.
  async function edited(said = "", change = {}) {
    const { id } = editing;
    setRowBusy(`edit:${id}`);
    setEditing(null);
    setRows((all) => all.map((c) => (c.id === id ? { ...c, ...change } : c)));
    await load();
    setOk(said);
    setRowBusy("");
  }
  async function remove({ id: cid, name, local_run }) {
    if (rowBusy) return;
    if (!window.confirm(local_run
      ? `Delete the local run "${name}" with its drafts, its emails and its events? Scores refresh on Recompute.`
      : `Delete campaign "${name}" and its events? Scores refresh on Recompute.`)) return;
    const from = document.activeElement;
    setRowBusy(`delete:${cid}`); setErr(""); setOk("");
    try {
      await deleteCampaign(tenantId, cid);
      await load();
      setOk(`Deleted "${name}".`);
      if (focusIsStill(from)) message.current?.focus();   // its row is gone: the line that says so
    } catch (e) { setErr(e.message); } finally { setRowBusy(""); }
  }

  return (
    <div className="panel fade-in">
      <div className="panel-head">
        <h2 ref={heading} tabIndex={-1} id={`${ids}-head`}>Campaigns</h2>
        <div className="section-actions">
          <button className="btn btn-xs" ref={toggle} onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Cancel" : "+ New campaign"}
          </button>
        </div>
      </div>

      {showForm && (
        <div className="form-panel">
          <div className="form-grid">
            <div className="form-field">
              <label htmlFor={`${ids}-1`}>Name</label>
              <input id={`${ids}-1`} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                     placeholder="e.g. Q1 Finance credential test" />
            </div>
            <div className="form-field">
              <label htmlFor={`${ids}-2`}>Tier</label>
              <select id={`${ids}-2`} value={form.tier} onChange={(e) => setForm({ ...form, tier: e.target.value })}>
                {Object.entries(TIERS).map(([value, words]) => <option key={value} value={value}>{words}</option>)}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor={`${ids}-3`}>Attack vector</label>
              <select id={`${ids}-3`} value={form.attack_vector} onChange={(e) => setForm({ ...form, attack_vector: e.target.value })}>
                {VECTORS.map((v) => <option key={v} value={v}>{vectorWords(v)}</option>)}
              </select>
            </div>
            <div className="form-field">
              <label htmlFor={`${ids}-4`}>GoPhish campaign id (optional)</label>
              <input id={`${ids}-4`} value={form.external_ref} onChange={(e) => setForm({ ...form, external_ref: e.target.value })}
                     placeholder="link to a GoPhish campaign" />
            </div>
          </div>
          <div className="form-actions">
            <button className="btn btn-primary" disabled={!form.name} aria-disabled={busy || undefined} onClick={submit}>
              {busy ? "Creating..." : "Create campaign"}
            </button>
          </div>
        </div>
      )}

      {/* live regions present from the start: what appears in them is said (RA15) */}
      <div role="status" ref={message} tabIndex={-1} className={ok ? "banner banner-ok" : undefined}>{ok}</div>
      <div role="alert" className={err ? "banner banner-error" : undefined}>{err}</div>

      {/* the table scrolls in a named box the keyboard reaches (T1) */}
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={`${ids}-head`}>
        {/* a first read that failed (O4: one of another shape too): a way to try again, as Users and Tokens have */}
        {!rows && err ? (
          <div className="center-msg"><button className="btn" onClick={() => { heading.current?.focus(); load(); }}>Try again</button></div>
        ) : !rows ? (
          <div className="center-msg"><span className="spinner" />Loading...</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th><th>Tier</th><th>Vector</th><th>Status</th>
                <th style={{ textAlign: "right" }}>Targets</th>
                {/* the people sent it: a figure of its own, never among the events (Phase 9c, D3); "-" when no send
                    is on record */}
                <th style={{ textAlign: "right" }}>Sent</th>
                <th style={{ textAlign: "right" }}>Events</th>
                <th>GoPhish</th><th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id}>
                  {/* the row's header: it describes the row's buttons (A-16, as Users' rows) */}
                  <th scope="row" className="name" id={`${ids}-c-${c.id}`}>{c.name}</th>
                  <td className="mono">T{c.tier}</td>
                  <td className="dim">
                    {vectorWords(c.attack_vector)}
                    {c.notice && (
                      <div role="note" style={{ fontSize: 11, color: "var(--high)", maxWidth: 220 }}>
                        {c.notice}
                      </div>
                    )}
                  </td>
                  <td>
                    {/* a local run's status moves only by its own Send, Halt and Complete (Phase 9c, R7): said here,
                        never chosen */}
                    {c.local_run ? (
                      <>
                        {c.status}
                        <div className="dim" style={{ fontSize: 11, maxWidth: 160 }}>
                          A local run: open it on the Simulations page.
                        </div>
                      </>
                    ) : (
                      <select className="inline" value={pending?.id === c.id ? pending.status : c.status}
                              aria-disabled={rowBusy ? true : undefined} aria-label={`Status of ${c.name}`}
                              onChange={(e) => setStatus(c.id, e.target.value)}>
                        {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
                      </select>
                    )}
                  </td>
                  <td className="num dim">{c.targets}</td>
                  <td className="num dim">{c.sent ?? "-"}</td>
                  <td className="num dim">{c.events}</td>
                  <td className="dim mono" style={{ fontSize: 12 }}>{c.external_ref || "-"}</td>
                  <td className="actions">
                    {!c.local_run && (
                      <button className="btn btn-xs" aria-disabled={rowBusy ? true : undefined}
                              aria-describedby={`${ids}-c-${c.id}`} onClick={() => edit(c)}>Edit</button>
                    )}
                    <button className="btn btn-xs btn-danger" aria-disabled={rowBusy ? true : undefined}
                            aria-describedby={`${ids}-c-${c.id}`} onClick={() => remove(c)}>
                      {rowBusy === `delete:${c.id}` ? "Deleting..." : "Delete"}</button>
                  </td>
                </tr>
              ))}
              {!rows.length && (
                <tr><td colSpan={9} className="faint" style={{ textAlign: "center", padding: 28 }}>
                  No campaigns yet. Create one, then link it to a GoPhish campaign to receive events.
                </td></tr>
              )}
            </tbody>
          </table>
        )}
      </ScrollBox>

      {editing && <EditCampaign tenantId={tenantId} campaign={editing} onSaved={edited} onUnchanged={() => edited()}
                                onCancel={() => setEditing(null)} />}
    </div>
  );
}
