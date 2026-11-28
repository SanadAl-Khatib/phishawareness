// Instants from the server (ISO 8601, UTC) shown in the viewer's own time
// zone and language. Nothing to show -> "".
function shown(iso, options) {
  if (!iso) return "";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, options).format(when);
}

export const localTime = (iso) => shown(iso, { hour: "numeric", minute: "2-digit" });
export const localDate = (iso) => shown(iso, { dateStyle: "medium" });
export const localDateTime = (iso) => shown(iso, { dateStyle: "medium", timeStyle: "short" });

// A calendar day from the server (YYYY-MM-DD: a trend's period) as "Jan 5" in the viewer's own language - read in
// UTC, so no time zone moves it to another day (Phase 8, S13b). What cannot be read is shown as it came.
export function shortDay(ymd) {
  const day = new Date(`${ymd}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return ymd;
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(day);
}
