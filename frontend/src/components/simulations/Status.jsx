import React from "react";

// A run's status (Phase 9c, R10-a): running in green, halted in orange, the others plain.
export default function Status({ status }) {
  const band = { running: "band-Low", halted: "band-High" }[status];
  return band ? <span className={`chip ${band}`}><span className="dot" />{status}</span>
    : <span className="pill">{status}</span>;
}
