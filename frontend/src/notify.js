// Phase 8, F5 (his 1.5, with the go's decision 3): toasts for three things ONLY - "Exported n selected people." and
// "Filters cleared." / "Selection cleared.", the last two with Undo (a state the page puts back on its own; nothing a
// server did is ever "undone" here). An Undo has no clock (F5b): it stays until it is used, dismissed or replaced. Everything else the console says stays in its notices, banners and live regions:
// this bus has no other way in. The view that acts calls `toasts.<one of the three>`; App's stack listens
// (components/Toasts.jsx).
export const SHORT = 4500;                    // a toast with nothing to do

const listeners = new Set();
let count = 0;
function say(text, undo = null) {
  count += 1;
  const toast = { id: count, text, undo, ms: undo ? null : SHORT };
  for (const hear of [...listeners]) hear(toast);
}

export const toasts = Object.freeze({
  exported: (n) => say(`Exported ${n} selected ${n === 1 ? "person" : "people"}.`),
  filtersCleared: (undo) => say("Filters cleared.", undo),
  selectionCleared: (undo) => say("Selection cleared.", undo),
});

export function listen(hear) {
  listeners.add(hear);
  return () => { listeners.delete(hear); };
}
