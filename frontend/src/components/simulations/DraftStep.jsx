import React, { useId, useState } from "react";
import { notReady } from "../../draftWords.js";
import { localDateTime, localTime } from "../../time.js";
import { dayOf } from "../SignInCountries.jsx";
import Said from "./Said.jsx";
import { EVENTS_MAX, TIER2, cameToNone, isDrafting, offeredKind } from "./run.js";

// Drafting a run's email (Phase 9c, R10-a; R2): the organisation's events to build on, picked before the draft - the
// newest ten ticked, at most ten; Draft - one request that answers when Claude has written (a Tier 3 run with someone
// who has no manager on file: two emails); and, when Claude's draft is not ready - declined, stopped, refused by the
// output gate, failed, or the request refused (a cap, no key, Claude turned off) - why, in the server's words, with the
// simulated draft and the organisation's kept ones OFFERED (decision 15: never used silently) - for a kind that has none
// they stay when the other kind's is there (N3652).
// `chosen`: the ids of the events ticked; `refused`: the last request to Claude was refused, and no draft has come
// since - {kind}, the kind it stands for (run.js `standing`).
const DAY = 10;                                            // an ISO time's day: Claude is told the event's UTC day

export default function DraftStep({ run, kinds, missing, context, chosen, onChoose, busy, note, refused, onClaude,
                                    onDraft, onRead }) {
  const id = useId();
  const events = context?.events || [];                    // the newest first, as the server orders them
  const [source, setSource] = useState("");                // the kept draft chosen
  const wait = busy ? true : undefined;
  const first = !kinds.some((k) => k.written);
  const lacking = !first && missing.length ? kinds.find((k) => !k.written).kind : undefined;
  const two = kinds.filter((k) => k.people.length).length > 1;
  const failed = kinds.filter((k) => k.failed);
  const offers = failed.length > 0 || refused || (missing.length > 0 && cameToNone(run));
  const kind = offeredKind(kinds, refused?.kind);
  const kept = offers ? run.kept.filter((k) => !kind || k.kind === kind) : [];
  const from = kept.find((k) => k.id === source) || kept[0];
  const drafting = busy === "claude" || (lacking && busy === `claude:${lacking}`);
  return (
    <div className="panel">
      <div className="panel-head"><h2>Draft the email</h2></div>
      <div className="panel-body">
        <p className="faint int-intro">
          Claude is given the company&apos;s name, industry and language, the tier, the vector, the run&apos;s
          department and the events ticked here - never a person&apos;s name or address.
          {two && " This run needs two emails: one from each person's manager, and a Tier 2 one for those with no "
            + "manager on file."}
        </p>
        {events.length > 0 ? (
          <fieldset className="field">
            <legend>The company&apos;s events the email may use - at most {EVENTS_MAX}</legend>
            {events.map((e) => {
              const on = chosen.includes(e.id);
              return (
                <label key={e.id} className="check">
                  <input type="checkbox" checked={on} disabled={!on && chosen.length >= EVENTS_MAX}
                         onChange={() => onChoose(on ? chosen.filter((x) => x !== e.id) : [...chosen, e.id])} />
                  {" "}{e.title}{" "}
                  <span className="faint">
                    {e.event_date ? dayOf(new Date(e.event_date).toISOString().slice(0, DAY)) : "no date"}
                  </span>
                </label>
              );
            })}
          </fieldset>
        ) : (
          <p className="faint int-intro">
            {context ? "The company has no events on file: the email uses none."
              : `The company's events could not be read here: the email uses the newest ${EVENTS_MAX}.`}
          </p>
        )}
        {isDrafting(run) && !busy && (
          <p className="banner banner-info flush">
            A draft is being written for this run since {localTime(run.drafting_since)}.{" "}
            <button type="button" className="btn btn-xs" onClick={onRead}>Read it again</button>
          </p>
        )}
        <Said note={note} at="draft" />
        {failed.map((k) => (
          <p key={k.kind} className="banner banner-error flush">
            {two && (k.kind === TIER2 ? "The Tier 2 draft: " : "The draft from their manager: ")}
            {notReady(k.failed, k.failed.provider === "simulated")}
            {k.written && " The draft below still stands."}
          </p>
        ))}
        <div className="form-actions">
          <button type="button" className={first || lacking ? "btn btn-primary" : "btn"} aria-disabled={wait}
                  onClick={() => onClaude(lacking)}>
            {drafting ? "Drafting..." : first ? "Draft with Claude" : lacking ? "Draft the missing email with Claude"
              : two ? "Draft both again with Claude" : "Draft again with Claude"}
          </button>
          {offers && (
            <button type="button" className="btn" aria-disabled={wait}
                    onClick={() => onDraft({ use: "simulated", ...(kind ? { kind } : {}) })}>
              {busy === "simulated" ? "Writing..." : "Use the simulated draft"}
            </button>
          )}
          {from && (
            <>
              <label htmlFor={`${id}-kept`} className="field-hint">or one approved for an earlier run</label>
              <select id={`${id}-kept`} className="select" value={from.id} onChange={(e) => setSource(e.target.value)}>
                {kept.map((k) => (
                  <option key={k.id} value={k.id}>
                    {run.tier === 3 && k.kind === TIER2 ? "Tier 2, " : ""}{localDateTime(k.approved_at)}
                  </option>
                ))}
              </select>
              <button type="button" className="btn" aria-disabled={wait}
                      onClick={() => onDraft({ use: "kept", draft: from.id })}>
                {busy === "kept" ? "Copying..." : "Use this kept draft"}
              </button>
            </>
          )}
        </div>
        <p role="status" className="faint int-intro" style={{ margin: "10px 0 0" }}>
          {busy.startsWith("claude") && (
            <>
              <span className="spinner" />Claude is writing{" "}
              {busy === "claude" && two ? "two emails - each" : "the email - it"} can take up to about two minutes.
            </>
          )}
        </p>
        {offers && (
          <p className="field-hint">
            The simulated draft is fixed text, labelled as not written by Claude.
            {from && " A kept draft is Claude's, copied from an earlier run: it needs an approval of its own here."}
          </p>
        )}
      </div>
    </div>
  );
}
