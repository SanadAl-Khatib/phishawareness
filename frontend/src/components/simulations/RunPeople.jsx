import React, { useId } from "react";
import ScrollBox from "../ScrollBox.jsx";
import { TIER2, kindFor } from "./run.js";

// A run's people (Phase 9c, R10-a), with the tier each is sent: in a Tier 3 run, someone with no manager on file gets
// the Tier 2 draft (decision 4 (1)).
const tierOf = (run, person) => `Tier ${person.effective_tier}${run.tier !== 3 ? ""
  : kindFor(run, person) === TIER2 ? " - no manager on file" : " - from their manager"}`;

export default function RunPeople({ run }) {
  const id = useId();
  return (
    <div className="panel">
      <div className="panel-head"><h2 id={id}>The people</h2></div>
      <ScrollBox className="panel-body" style={{ padding: 0 }} labelledBy={id}>
        <table className="table">
          <thead><tr><th>Name</th><th>Department</th><th>Their email</th></tr></thead>
          <tbody>
            {run.people.map((p) => (
              <tr key={p.employee_id}>
                <th scope="row" className="name">{p.full_name}</th>
                <td className="dim">{p.department}</td>
                <td className="dim">{tierOf(run, p)}</td>
              </tr>
            ))}
            {!run.people.length && (
              <tr><td colSpan={3} className="faint" style={{ textAlign: "center", padding: 28 }}>
                Nobody is left in this run - everyone it was made for has been removed from the roster.
              </td></tr>
            )}
          </tbody>
        </table>
      </ScrollBox>
    </div>
  );
}
