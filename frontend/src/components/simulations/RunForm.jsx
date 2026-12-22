import React, { useCallback, useEffect, useId, useState } from "react";
import { UNREAD_CHANGE, listRoster } from "../../api.js";
import { useLatest } from "../../hooks.js";
import { createRun } from "../../simApi.js";
import { people } from "../shared.jsx";
import PeoplePicker from "./PeoplePicker.jsx";
import { PEOPLE_MAX, TIERS, VECTORS, VECTOR_HINT } from "./run.js";

// A new run (Phase 9c, R10-a; decisions 5, 7, 47): its name, tier and vector, and its audience - a whole department or
// picked people, one of the two -, from the organisation's roster (Manage's list). Nothing is written or sent here: the
// run opens as a draft (`onMade`, told whether the form is still there: cancelled, or another run opened meanwhile, it
// is not). The server holds it to the rules said here - its refusal is shown as it writes it, with the form as typed; a
// run made whose answer cannot be read is said by the list (`onUnread`).
const BLANK = { name: "", tier: "1", vector: "credential_harvest", audience: "department", department: "", ids: [] };

// `cap`: the people a run may have now - the create holds it to that; not said by an older server: at most ten.
export default function RunForm({ tenantId, cap: saved, onMade, onUnread }) {
  const cap = saved ?? PEOPLE_MAX;
  const whose = typeof saved !== "number" ? " - fewer when the super administrator saved a lower number"
    : cap < PEOPLE_MAX ? ", the number the super administrator saved" : "";
  const id = useId();
  const latest = useLatest();
  const formThere = useLatest();                          // the create's own: its answer may come when the form is gone
  const [roster, setRoster] = useState(null);             // the active people, by name
  const [rosterErr, setRosterErr] = useState("");
  const [form, setForm] = useState(BLANK);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const edit = (change) => setForm((f) => ({ ...f, ...change }));

  const load = useCallback(() => {
    const current = latest();
    setRosterErr("");
    listRoster(tenantId).then((rows) => current() && setRoster(rows.filter((r) => r.active !== false)
      .sort((a, b) => a.full_name.localeCompare(b.full_name)))).catch((e) => current() && setRosterErr(e.message));
  }, [tenantId, latest]);
  useEffect(() => { load(); }, [load]);

  const counts = new Map();
  for (const p of roster || []) counts.set(p.department, (counts.get(p.department) || 0) + 1);
  const departments = [...counts].sort(([a], [b]) => a.localeCompare(b));
  const whole = form.audience === "department";
  const complete = form.name.trim() && (whole ? form.department : form.ids.length);

  async function submit() {
    if (busy) return;
    setErr("");
    setBusy(true);
    const there = formThere();
    try {
      const run = await createRun(tenantId, { name: form.name.trim(), tier: Number(form.tier), vector: form.vector,
        ...(whole ? { department: form.department } : { employee_ids: form.ids }) });
      onMade(run, there());
    } catch (e) {
      if (e.code === UNREAD_CHANGE) onUnread(e.message, there());
      else setErr(e.message);
    } finally { setBusy(false); }
  }

  return (
    <div className="form-panel">
      <div className="form-grid">
        <div className="form-field">
          <label htmlFor={`${id}-name`}>Name</label>
          <input id={`${id}-name`} value={form.name} maxLength={200} placeholder="e.g. Payroll check, Finance"
                 onChange={(e) => edit({ name: e.target.value })} />
        </div>
        <div className="form-field">
          <label htmlFor={`${id}-tier`}>Tier</label>
          <select id={`${id}-tier`} value={form.tier} onChange={(e) => edit({ tier: e.target.value })}>
            {Object.entries(TIERS).map(([tier, words]) => <option key={tier} value={tier}>{words}</option>)}
          </select>
        </div>
        <div className="form-field">
          <label htmlFor={`${id}-vector`}>Attack vector</label>
          <select id={`${id}-vector`} value={form.vector} onChange={(e) => edit({ vector: e.target.value })}>
            {Object.entries(VECTORS).map(([vector, words]) => <option key={vector} value={vector}>{words}</option>)}
          </select>
          <span className="field-hint">{VECTOR_HINT[form.vector]}</span>
        </div>
      </div>
      {form.tier === "3" && (
        <p className="field-hint">
          Each email comes from the person&apos;s own manager; someone with no manager on file gets a Tier 2 email, from
          a second draft.
        </p>
      )}

      <fieldset className="field" style={{ marginTop: 14 }}>
        <legend>Who gets it</legend>
        <label className="check">
          <input type="radio" name={`${id}-who`} checked={whole} onChange={() => edit({ audience: "department" })} />
          {" "}A whole department
        </label>
        <label className="check">
          <input type="radio" name={`${id}-who`} checked={!whole} onChange={() => edit({ audience: "people" })} />
          {" "}People you pick
        </label>
        <div className="field-hint">
          At most {people(cap)} a run{whose}. Only active, made-up people: every address on a reserved domain (.example,
          .test, .invalid or .localhost).
        </div>
      </fieldset>
      {rosterErr ? (
        <>
          <p className="banner banner-error flush">Couldn&apos;t load the people: {rosterErr}</p>
          <button type="button" className="btn btn-xs" onClick={load}>Try again</button>
        </>
      ) : !roster ? <p className="center-msg"><span className="spinner" />Loading the people...</p> : whole ? (
        <div className="field">
          <label htmlFor={`${id}-department`}>Department</label>
          <select id={`${id}-department`} className="select" value={form.department}
                  onChange={(e) => edit({ department: e.target.value })}>
            <option value="">Choose a department</option>
            {departments.map(([name, n]) => (
              <option key={name} value={name} disabled={n > cap}>
                {name} - {people(n)}{n > cap ? ", too many for a run: pick people instead" : ""}
              </option>
            ))}
          </select>
        </div>
      ) : <PeoplePicker people={roster} chosen={form.ids} cap={cap} onChange={(ids) => edit({ ids })} />}

      <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
      <div className="form-actions">
        <button type="button" className="btn btn-primary" disabled={!complete} aria-disabled={busy || undefined}
                onClick={submit}>{busy ? "Making the run..." : "Make the run"}</button>
        <span className="field-hint">Nothing is written or sent yet: the run opens as a draft.</span>
      </div>
    </div>
  );
}
