import React from "react";

// A table wider than the screen scrolls in a box of its own (Phase 8, T1 - the user's answer of 29 Nov: "tables
// scroll inside a named, focusable box", as Trends' table and the portal's do): a region the keyboard reaches - Tab to
// it, then the arrow keys scroll it (axe's scrollable-region-focusable) - named by its panel's heading (`labelledBy`)
// or, where the panel holds more than the table, by its own words (`label`). `.scroll-x` positions it: what is placed
// absolutely in it stays inside (FB1).
export default function ScrollBox({ labelledBy, label, className = "", style, children }) {
  return (
    <div className={className ? `scroll-x ${className}` : "scroll-x"} role="region" tabIndex={0}
         aria-labelledby={labelledBy} aria-label={labelledBy ? undefined : label} style={style}>
      {children}
    </div>
  );
}
