// The organisation's own days (Phase 7b, review FX66, N507 - as the portal page's, N595-N597). "Allow until"
// counts them - today, the default a week on, at most 30 days on - and an allowance's last day is named by them,
// by the time zone the review list says for each entry's organisation: UTC when it names none, or one this
// browser does not know (the server's own rule). The viewer's zone counts for nothing.
export function zoneOf(name) {
  if (typeof name !== "string" || !name) return "UTC";
  try {
    new Intl.DateTimeFormat("en-GB", { timeZone: name });
    return name;
  } catch {
    return "UTC";
  }
}
// the organisation's date at the instant `ms`, as a date field holds it ("2026-11-28")
export function orgDay(ms, zone) {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: zoneOf(zone), year: "numeric", month: "2-digit",
                                                   day: "2-digit" }).formatToParts(new Date(ms));
  const part = (type) => parts.find((p) => p.type === type).value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}
// a day `n` days on - calendar days, whatever the zone
export const daysOn = (day, n) => new Date(Date.parse(`${day}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
// a day in the emails' words: "28 November 2026"
export const dayWords = (day) => new Date(`${day}T12:00:00Z`)
  .toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
// the organisation's last day of an allowance that lasts until `until` - its next midnight there (N330); nothing for
// an instant it cannot read, as time.js (review FX90: Intl throws on an invalid date)
export const lastDayOf = (until, zone) => {
  const end = Date.parse(until);
  return Number.isNaN(end) ? "" : dayWords(orgDay(end - 1, zone));
};
