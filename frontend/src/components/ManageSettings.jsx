import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { UNREAD_CHANGE, getSettings, updateSettings, recompute } from "../api.js";
import { focusIsStill, useLatest } from "../hooks.js";
import { Icon } from "./icons.jsx";
import SignInCountries from "./SignInCountries.jsx";

// the blend's formula as docs/Administration.md writes it, each product with an x (Phase 9b, its Gate 1's 6.2: the
// typography commit e7c3411 had made each one a minus sign, so the formula read as a difference)
const MODES = [
  { key: "average", label: "Average",
    desc: "Decayed mean of all campaign residuals. Steady; one lapse fades over time." },
  { key: "peak", label: "Peak",
    desc: "Worst decayed residual only. Unforgiving; a single deep compromise dominates." },
  { key: "blend", label: "Blend",
    desc: "alpha x peak + (1-alpha) x average. Balances the worst event against the overall pattern." },
];

export default function ManageSettings({ tenantId, role }) {
  const ids = useId();            // each label tied to its field (FR1, RA4)
  const isAdmin = role === "org_admin" || role === "super_admin";
  const [cfg, setCfg] = useState(null);
  const [mode, setMode] = useState("blend");
  const [alpha, setAlpha] = useState(0.5);
  const [overrideAgg, setOverrideAgg] = useState(true);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");
  const [recomputing, setRecomputing] = useState(false);
  const [recomputed, setRecomputed] = useState(false);
  const message = useRef(null);       // the status region: the focus lands here when Save has nothing left to save

  const latest = useLatest();

  const load = useCallback(() => {
    setErr("");
    const current = latest();
    getSettings(tenantId).then((c) => {
      if (!current()) return;
      setCfg(c);
      setMode(c.aggregation);
      setAlpha(c.blend_alpha);
      setOverrideAgg(c.aggregation_source === "tenant");
      setDirty(false);
    }).catch((e) => current() && setErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const change = (fn) => { fn(); setDirty(true); setSavedMsg(""); setRecomputed(false); };

  // Busy, Save and Recompute now are aria-disabled, never disabled - a disabled button drops the keyboard focus
  // (RA15, FX9's rule): each refuses while its work is on the way.
  async function save() {
    if (saving) return;
    const from = document.activeElement;
    setSaving(true);
    setErr("");
    try {
      // If "use server default" is chosen, send null to clear the override.
      const body = overrideAgg
        ? { aggregation: mode, blend_alpha: mode === "blend" ? Number(alpha) : cfg.blend_alpha }
        : { aggregation: null, blend_alpha: null };
      const c = await updateSettings(tenantId, body);
      setCfg(c);
      setMode(c.aggregation);
      setAlpha(c.blend_alpha);
      setOverrideAgg(c.aggregation_source === "tenant");
      setDirty(false);
      setSavedMsg("Saved. Recompute to apply the change to stored scores.");
      // Save has nothing left to save - it is disabled, as before a change: the focus goes to the line that says it
      // saved, never to the page body
      if (focusIsStill(from)) message.current?.focus();
    } catch (e) {
      // saved, its answer unread (C-4, N1131): said where "Saved" is, with what to do to see the model - nothing is
      // left to save
      if (e.code === UNREAD_CHANGE) {
        setDirty(false);
        setSavedMsg(e.message);
        if (focusIsStill(from)) message.current?.focus();
      } else setErr(e.message);
    }
    finally { setSaving(false); }
  }

  async function doRecompute() {
    if (recomputing) return;
    setRecomputing(true);
    setErr("");                       // each action starts clean: the same error again is said again
    try { await recompute(tenantId); setRecomputed(true); setSavedMsg(""); }
    catch (e) { setErr(e.message); }
    finally { setRecomputing(false); }
  }

  // the sign-in countries (Phase 7b): administrators only, whatever the scoring model's load does
  const countries = isAdmin && <SignInCountries key={tenantId} tenantId={tenantId} />;
  if (err && !cfg) {
    return <div className="fade-in int-wrap"><div className="center-msg">Couldn't load settings: {err}</div>{countries}</div>;
  }
  if (!cfg) {
    return <div className="fade-in int-wrap"><div className="center-msg"><span className="spinner" />Loading...</div>{countries}</div>;
  }

  return (
    <div className="fade-in int-wrap">
      <div className="panel">
        <div className="panel-head"><h2>Scoring model</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            How each person's campaign residuals combine into their headline Human Risk
            Score. This is a defensible, org-level choice - pick one and keep it consistent
            so trends stay comparable. Changes apply on the next <strong>Recompute</strong>.
          </p>

          <div className="set-effective">
            <span className="faint">Currently scoring with</span>{" "}
            <span className="pill">{cfg.aggregation}{cfg.aggregation === "blend" ? ` - alpha=${cfg.blend_alpha}` : ""}</span>{" "}
            <span className={`int-status ${cfg.aggregation_source === "tenant" ? "ok" : "off"}`}>
              <span aria-hidden="true">{cfg.aggregation_source === "tenant" ? "● " : "○ "}</span>
              {cfg.aggregation_source === "tenant" ? "org override" : "server default"}
            </span>
          </div>

          {isAdmin ? (
            <>
              <label className="set-toggle">
                <input type="checkbox" checked={overrideAgg}
                       onChange={(e) => change(() => setOverrideAgg(e.target.checked))} />
                <span>Override the server default (<code>{cfg.default_aggregation}
                  {cfg.default_aggregation === "blend" ? ` - alpha=${cfg.default_blend_alpha}` : ""}</code>) for this organization</span>
              </label>

              <div className={`set-modes ${overrideAgg ? "" : "disabled"}`}>
                {MODES.map((m) => (
                  <label key={m.key} className={`set-mode ${mode === m.key ? "sel" : ""}`}>
                    <input type="radio" name="agg" value={m.key} disabled={!overrideAgg}
                           checked={mode === m.key}
                           onChange={() => change(() => setMode(m.key))} />
                    <div>
                      <div className="set-mode-label">{m.label}</div>
                      <div className="faint set-mode-desc">{m.desc}</div>
                    </div>
                  </label>
                ))}
              </div>

              {overrideAgg && mode === "blend" && (
                <div className="set-alpha">
                  <label htmlFor={`${ids}-1`}>Blend alpha (peak weight): <strong>{Number(alpha).toFixed(2)}</strong></label>
                  <input id={`${ids}-1`} type="range" min="0" max="1" step="0.05" value={alpha}
                         onChange={(e) => change(() => setAlpha(e.target.value))} />
                  <div className="faint set-alpha-scale">
                    <span>0 = all average</span><span>1 = all peak</span>
                  </div>
                </div>
              )}

              {/* live regions present from the start: what appears in them is said (RA15) - one for the outcome
                  (a save, a recompute: never both at once), one for an error */}
              <div role="alert" className={err ? "banner banner-error" : undefined}
                   style={err ? { marginTop: 12 } : undefined}>{err}</div>
              <div role="status" ref={message} tabIndex={-1}
                   className={savedMsg || recomputed ? "banner banner-ok" : undefined}
                   style={savedMsg || recomputed ? { marginTop: 12 } : undefined}>
                {savedMsg || (recomputed ? "Recompute complete - scores now reflect this model." : "")}
              </div>

              <div className="form-actions" style={{ marginTop: 14 }}>
                <button className="btn btn-primary" disabled={!dirty} aria-disabled={saving || undefined} onClick={save}>
                  {saving ? "Saving..." : "Save"}
                </button>
                <button className="btn" aria-disabled={recomputing || undefined} onClick={doRecompute}>
                  {recomputing ? <><span className="spinner" />Recomputing...</> : <><Icon name="recompute" />Recompute now</>}
                </button>
              </div>
            </>
          ) : (
            <p className="faint">Only an administrator can change the scoring model.</p>
          )}
        </div>
      </div>
      {countries}
    </div>
  );
}
