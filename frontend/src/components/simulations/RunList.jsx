import React, { useId } from "react";
import { localDateTime } from "../../time.js";
import Status from "./Status.jsx";
import { vectorWords } from "./run.js";

// The organisation's local runs, the newest first (Phase 9c, R10-a) - GET .../sim/runs, one row each.
export default function RunList({ runs, onOpen }) {
  const id = useId();
  return (
    <table className="table">
      <thead>
        <tr>
          <th>Name</th><th>Tier</th><th>Vector</th><th>Status</th><th style={{ textAlign: "right" }}>People</th>
          <th>Made</th><th>Sent</th><th><span className="sr-only">Actions</span></th>
        </tr>
      </thead>
      <tbody>
        {runs.map((r) => (
          <tr key={r.id}>
            <th scope="row" className="name" id={`${id}-${r.id}`}>{r.name}</th>
            <td className="mono">T{r.tier}</td>
            <td className="dim">{vectorWords(r.vector)}</td>
            <td><Status status={r.status} /></td>
            <td className="num dim">{r.people}</td>
            <td className="dim">{localDateTime(r.created_at)}</td>
            <td className="dim">{r.sent_at ? localDateTime(r.sent_at) : "not sent"}</td>
            <td className="actions">
              <button type="button" className="btn btn-xs" aria-describedby={`${id}-${r.id}`}
                      onClick={() => onOpen(r.id)}>Open</button>
            </td>
          </tr>
        ))}
        {!runs.length && (
          <tr><td colSpan={8} className="faint" style={{ textAlign: "center", padding: 28 }}>
            No runs yet. Make one, draft its email, approve it, then send it to the demo inbox.
          </td></tr>
        )}
      </tbody>
    </table>
  );
}
