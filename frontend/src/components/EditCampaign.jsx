import React, { useId, useState } from "react";
import { updateCampaign } from "../api.js";
import Dialog from "./Dialog.jsx";
import { TIERS } from "./simulations/run.js";

export const VECTORS = ["link_only", "credential_harvest", "attachment_download", "chatbot", "mixed"];
export const vectorWords = (vector) => vector.replace(/_/g, " ");

// A campaign's tier and attack vector, corrected after it was made (N3942): a GoPhish sync gives a campaign it does not
// know Tier 2 and credential harvest, and the tier moves people's scores. Never a local run's: both are what its drafts
// were written for (backend sim_guards.refuse_edit). `campaign`: its row; `onSaved(said, change)`: saved - what it is
// now, in words, and what was sent; `onUnchanged()`: Save with nothing changed against the row, which may be older than
// the campaign (N3948); `onCancel()`: closed, nothing sent.
export default function EditCampaign({ tenantId, campaign, onSaved, onUnchanged, onCancel }) {
  const ids = useId();
  const [tier, setTier] = useState(campaign.tier);
  const [vector, setVector] = useState(campaign.attack_vector);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // the server refuses "mixed" with a GoPhish number; a campaign linked before it did still shows it
  const offered = VECTORS.filter((v) => v !== "mixed" || !campaign.external_ref || v === campaign.attack_vector);

  async function submit(e) {
    e.preventDefault();
    if (busy) return;
    const change = {};
    if (tier !== campaign.tier) change.tier = tier;
    if (vector !== campaign.attack_vector) change.attack_vector = vector;
    if (!Object.keys(change).length) {
      onUnchanged();
      return;
    }
    setErr("");
    setBusy(true);
    try {
      await updateCampaign(tenantId, campaign.id, change);
    } catch (ex) {
      setBusy(false);
      setErr(ex.message);
      return;
    }
    const now = [change.tier && `Tier ${change.tier}`, change.attack_vector && vectorWords(change.attack_vector)];
    onSaved(`Saved "${campaign.name}": ${now.filter(Boolean).join(", ")}.`
      + (change.tier ? " Scores refresh on Recompute." : " Their details refresh on Recompute."), change);
  }

  function cancel() {
    if (!busy) onCancel();
  }

  return (
    <Dialog title={`Edit "${campaign.name}"`} describedBy={`${ids}-text`} onCancel={cancel}>
      <p id={`${ids}-text`}>
        A new tier can change the scores of the people in this campaign at the next Recompute, or at the nightly one.
        A new attack vector changes no score; it moves the &quot;reached&quot; percentage in their details, also at
        the next Recompute.
      </p>
      <form onSubmit={submit}>
        <div className="field">
          <label htmlFor={`${ids}-tier`}>Tier</label>
          <select id={`${ids}-tier`} className="select" value={tier} aria-disabled={busy || undefined}
                  onChange={(e) => !busy && setTier(Number(e.target.value))}>
            {Object.entries(TIERS).map(([value, words]) => <option key={value} value={value}>{words}</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor={`${ids}-vector`}>Attack vector</label>
          <select id={`${ids}-vector`} className="select" value={vector} aria-disabled={busy || undefined}
                  onChange={(e) => !busy && setVector(e.target.value)}>
            {offered.map((v) => <option key={v} value={v}>{vectorWords(v)}</option>)}
          </select>
        </div>
        {/* a live region present from the start: a refusal that appears in it is announced */}
        <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
        <div className="form-actions">
          <button className="btn btn-primary" aria-disabled={busy || undefined}>{busy ? "Saving..." : "Save"}</button>
          <button type="button" className="btn" onClick={cancel} aria-disabled={busy || undefined}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
