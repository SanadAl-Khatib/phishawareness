// What the sign-in screens of Phase 7a share - the Security page and the
// administrators' "To review" list: where a sign-in came from, in words, as
// far as the server knows it (nothing made up).
const APPS = { console: "Console", portal_admin: "Portal admin pages" };

export const appOf = (row) => APPS[row.app] || row.app;
// `start`: the words begin a sentence
export const browserOf = (row, start = false) => row.browser || (start ? "Unknown browser" : "unknown browser");
export const networkOf = (row) => (row.network ? `network ${row.network}` : "unknown network");
// an event's count, when there was more than one (heavy guessing: how many wrong passwords)
export const timesOf = (row) => (row.count > 1 ? ` (${row.count} times)` : "");
