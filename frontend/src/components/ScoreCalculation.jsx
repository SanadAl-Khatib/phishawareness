import React from "react";

// How this score is calculated (Phase 9c, C5 and C7 - PLAN_PHASE9C_BUILD.md section 8): the formula, today's
// weights beside the learned ones, the worked example, the bands - and, from a person's drawer, that person's
// (`settings.person`, the address's `#/calculation?person=<id>`). App gives it `settings` and `onSettings` as it
// gives Trends. A stub of the shell (S4); C5 builds the view here (A1: its accessibility is Phase 10's).
export default function ScoreCalculation() {
  return (
    <div className="fade-in">
      <div className="panel">
        <div className="panel-body"><p className="faint">This page is still being built.</p></div>
      </div>
    </div>
  );
}
