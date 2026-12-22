// What each organisation is called where one is chosen - the AI provider's ticks, the top bar's choice, the palette
// (Phase 9c, F-c; R11-3): its name; and, only when another on the list has the same name, the day it was created too, as
// the Organisations page shows it - "Load sample data" beside the demo organisation makes a second one of its name, and
// a wrong tick sends the wrong one's context to Claude. Of one name and one day: the time as well. One whose day the
// server does not tell keeps its name.
import { localDate, localDateTime } from "./time.js";

const count = (texts) => texts.reduce((so, text) => so.set(text, (so.get(text) || 0) + 1), new Map());

// {id: what to call it}, in the list's order
export function orgLabels(orgs) {
  const names = count(orgs.map((o) => o.name));
  const byDay = (o) => (names.get(o.name) > 1 && o.created_at ? `${o.name} - created ${localDate(o.created_at)}` : o.name);
  const days = count(orgs.map(byDay));
  return new Map(orgs.map((o) => [o.id, days.get(byDay(o)) > 1 && o.created_at
    ? `${o.name} - created ${localDateTime(o.created_at)}` : byDay(o)]));
}
