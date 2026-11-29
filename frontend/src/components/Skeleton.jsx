import React from "react";

// Phase 8, F6 (his 1.6): a view being read, drawn as its shape - quiet bars where its rows (`rows`), its tiles and
// panels (`overview`) or its chart (`chart`) will be - and SAID in the view's own words ("Loading people..."): a status
// region marked busy, holding the words; the bars are not read. Inside a status region of the view's own (Trends',
// there from the start), it is no region of its own (`live={false}`): one region says it.
export default function Skeleton({ words, shape = "rows", rows = 7, live = true, className = "" }) {
  const drawn = (
    <div className={`skeleton skeleton-${shape}`} aria-hidden="true">
      {shape === "rows" && Array.from({ length: rows + 1 }, (_, i) => (
        <div key={i} className={`skeleton-bar${i === 0 ? " head" : ""}`} />
      ))}
      {shape === "overview" && (
        <>
          <div className="skeleton-tiles">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton-tile" />)}</div>
          <div className="skeleton-block" />
        </>
      )}
      {shape === "chart" && <div className="skeleton-block" />}
    </div>
  );
  const said = <span className="sr-only">{words}</span>;
  return live
    ? <div className={`skeleton-wrap ${className}`.trim()} role="status" aria-busy="true">{said}{drawn}</div>
    : <div className={`skeleton-wrap ${className}`.trim()}>{said}{drawn}</div>;
}
