// Instants from the server (ISO 8601, UTC) shown in the viewer's own time
// zone and language. Nothing to show -> "".
function shown(iso, options) {
  if (!iso) return "";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "";
  return new Intl.DateTimeFormat(undefined, options).format(when);
}

// Every time of day in 24 hours, as the portal writes it - "04:03", never "4:03 AM"; just after midnight "00:05" -
// the language's own short time (Phase 8, N1138, N1340): the 24-hour cycle is named (`hourCycle: "h23"`), since
// `hour12: false` alone gives "24:05" in some engines. A time alone is the time of a date and time.
const CLOCK = { timeStyle: "short", hourCycle: "h23" };
export const localTime = (iso) => shown(iso, CLOCK);
// ... to the second: what a person does with an email comes seconds apart (Phase 9c, R10-c - the live trace)
export const localClock = (iso) => shown(iso, { ...CLOCK, timeStyle: "medium" });
export const localDate = (iso) => shown(iso, { dateStyle: "medium" });
export const localDateTime = (iso) => shown(iso, { dateStyle: "medium", ...CLOCK });

// A calendar day from the server (YYYY-MM-DD: a trend's period) as "Jan 5" in the viewer's own language - read in
// UTC, so no time zone moves it to another day (Phase 8, S13b). What cannot be read is shown as it came.
export function shortDay(ymd) {
  const day = new Date(`${ymd}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return ymd;
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(day);
}
