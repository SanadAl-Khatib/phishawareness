import React from "react";

// A QR code drawn from the server's rows of modules ("1" = dark; backend
// app/accounts/qr.py). Nothing is loaded or embedded as an image, so any
// content security policy lets it show (Phase 6b, Gate 1 G7). Always dark on
// a light ground, whatever the console's colours are, inside the light border
// of four modules a reader needs (the rows come without it).
const BORDER = 4;

export default function QrCode({ rows, label }) {
  const size = rows.length + 2 * BORDER;
  let d = "";                           // one closed rectangle per run of dark modules
  rows.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      if (row[x] !== "1") {
        x += 1;
        continue;
      }
      let width = 1;
      while (row[x + width] === "1") width += 1;
      d += `M${x + BORDER} ${y + BORDER}h${width}v1h-${width}z`;
      x += width;
    }
  });
  return (
    <svg className="qr" role="img" aria-label={label} viewBox={`0 0 ${size} ${size}`}
         shapeRendering="crispEdges">
      <rect width={size} height={size} fill="#fff" />
      <path d={d} fill="#000" />
    </svg>
  );
}
