// Bringing a part of a run's page to the top of the window (Phase 9c, R10-d; N3621): under the console's bar, where that
// stays in sight (App's .topbar: one row or two, and it scrolls away on a phone).
const GAP = 8;

export function toTheTop(box) {
  const bar = document.querySelector(".topbar");
  const covered = bar && getComputedStyle(bar).position === "sticky" ? bar.offsetHeight : 0;
  box.style.scrollMarginTop = `${covered + GAP}px`;
  box.scrollIntoView?.({ block: "start" });
}
