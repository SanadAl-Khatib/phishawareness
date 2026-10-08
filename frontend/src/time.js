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
