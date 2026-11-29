// Phase 8, F3 (his 1.3): People's view, saved per organisation on this browser - its filters and its sort, read with
// the address's own rules (route.js: a field the view does not know, or a value it does not know, is dropped - its
// type too); NEVER its search text (G9: a name or an email may be in it). Storage that throws is a page that forgets.
import { settingsOf } from "./route.js";

const PREFIX = "phish_people_view_";
const PROBE = `${PREFIX}?`;                    // never an organisation's id: "?" is not in one

// the saved view of this organisation - or null: none, or nothing in it People knows
export function readView(tenantId) {
  try {
    const view = settingsOf("people", JSON.parse(localStorage.getItem(PREFIX + tenantId)));
    return Object.keys(view).length ? view : null;
  } catch {
    return null;
  }
}

// what is shown is the view kept; People's first look keeps nothing
export function writeView(tenantId, settings) {
  const view = settingsOf("people", settings);
  try {
    if (Object.keys(view).length) localStorage.setItem(PREFIX + tenantId, JSON.stringify(view));
    else localStorage.removeItem(PREFIX + tenantId);
  } catch { /* storage refuses: the page forgets */ }
}

// whether this browser keeps them at all (the note says "saved" only then)
export function canKeep() {
  try {
    localStorage.setItem(PROBE, "1");
    localStorage.removeItem(PROBE);
    return true;
  } catch {
    return false;
  }
}

// a sign-out takes them away on this browser
export function forgetViews() {
  try {
    const keys = [];
    for (let i = 0; i < localStorage.length; i += 1) keys.push(localStorage.key(i));
    for (const key of keys) if (key?.startsWith(PREFIX)) localStorage.removeItem(key);
  } catch { /* storage refuses: nothing was kept */ }
}
