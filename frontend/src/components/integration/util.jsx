import React, { useState } from "react";

export function timeAgo(iso) {
  if (!iso) return "never";
  const secs = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (secs < 60) return "just now";
  const mins = secs / 60;
  if (mins < 60) return `${Math.floor(mins)} min ago`;
  const hrs = mins / 60;
  if (hrs < 24) return `${Math.floor(hrs)} h ago`;
  return `${Math.floor(hrs / 24)} d ago`;
}

export function Copy({ text }) {
  const [done, setDone] = useState(false);
  return (
    <button className="btn-ghost btn-sm" onClick={async () => {
      try { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }
      catch { /* clipboard blocked; user can select manually */ }
    }}>{done ? "Copied" : "Copy"}</button>
  );
}
