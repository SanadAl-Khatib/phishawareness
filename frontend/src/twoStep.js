// What the screens of two-step sign-in share (Phase 6b).
import { localDate, localDateTime, localTime } from "./time.js";

const WRONG_RECOVERY_CODE = "That recovery code is not right - check it and type it again.";

// Is what was typed an authenticator app's code - six digits (any script's,
// spaces aside), as the server tells the two kinds apart? Anything else typed
// where either kind is taken is a recovery code.
export const looksLikeAppCode = (typed) => /^\p{Nd}{6}$/u.test(typed.replace(/\s/g, ""));

// Is what was typed a COMPLETE code of the authenticator app - what the
// servers' own check (totp.normalise, both apps) reads as one (the user's
// Gate 2 answer A1; N643, N652)? At most 64 characters that, with every
// white-space character dropped, are six decimal digits of any script.
// White space is exactly what Python's str.split() drops - 29 code points:
// U+0009 to U+000D, U+001C to U+001F, U+0020, U+0085, U+00A0, U+1680, U+2000
// to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000 (not U+FEFF, which
// JavaScript's trim() drops). Written in escapes only: completeCode.test.js
// reads that line. The digits are the browser's own list - a browser newer
// than the servers can know six digits they do not (SECURITY.md).
// eslint-disable-next-line no-control-regex -- U+001C to U+001F are white space to the servers
const CODE_SPACE = /[\u0009-\u000d\u001c-\u001f\u0020\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/g;
export const isCompleteCode = (value) => value.length <= 64 && /^\p{Nd}{6}$/u.test(value.replace(CODE_SPACE, ""));

// The sentence for a refused code (api.js ApiError with the backend's
// StepRefusedOut): the server's own, plus what the page knows - how many
// tries this sign-in still has, or from when (checkedAgain) a locked
// account's codes are checked again. `recovery`: a recovery code was typed - the
// server's sentence speaks of the authenticator app. Any other refusal: its
// sentence as it is.
export function refusalText(e, { recovery = false } = {}) {
  if (e.code === "wrong_code") {
    const said = recovery ? WRONG_RECOVERY_CODE : e.message;
    if (e.triesLeft === null) return said;
    return `${said} ${e.triesLeft === 1 ? "1 try" : `${e.triesLeft} tries`} left.`;
  }
  if (e.code === "locked") {
    const at = checkedAgain(e.until);
    return at ? `${e.message} Try again after ${at}.` : e.message;
  }
  return e.message;
}

// From when a locked account's codes are checked again, in the viewer's own
// time: the time - and the date too when that is not today (a lock can last
// a day - review S1). Nothing usable -> "".
export function checkedAgain(until, now = new Date()) {
  const today = localDate(until) === localDate(now.toISOString());
  return today ? localTime(until) : localDateTime(until);
}

// A key that is no longer the one waiting (the backend's 409 `no_secret`), in
// the console's own words: the server's sentence speaks of showing the QR
// code again - a control these screens do not have (review FX6). At the
// set-up of a sign-in the new key is shown at once; in the Account view the
// change starts again - as it does after the new app's key took its last
// wrong code (review FX15).
export const KEY_CHANGED = "This key is no longer the one waiting - another sign-in to this account asked for a "
  + "new one. Delete the entry you just added in the app, scan the QR code shown now, and type the code the "
  + "app then shows.";
export const KEY_GONE = "The key you scanned is no longer waiting - its half hour is up, or this change was given "
  + "up or begun again somewhere else. Delete the entry you just added in the app, then start again here.";
export const KEY_TRIED_OUT = "That code is not right, and that was the last try for this key: it is no longer "
  + "waiting. Delete the entry you just added in the app, then start again here.";

// Until when the new app's key waits (the backend's `until`), said with the
// code field like the sign-in's finishBy (review FX15). Nothing usable -> "".
export function keyWaitsUntil(until) {
  const at = localTime(until);
  return at ? `Finish by ${at} - after that, the key no longer works and you start again.` : "";
}

// A second step that cannot go on: the sentence for the password form - the
// server's own when the sign-in is over, the console's when this page's
// sign-in is no longer the one this browser is in the middle of (another tab
// began one since: the server answers `not_this_sign_in` and ends nothing -
// review FX14). Block stopped it from a network outside the countries the
// organisation trusts (Phase 7b, N190 - `needs_approval`): it has ended too, and
// the server's sentence says what comes next - and, when the code typed was a
// recovery code (the answer's `recovery_used`, the user's Gate 2 answer C1,
// N645), after it that the code is used up. null: it can go on.
const OTHER_SIGN_IN = "Another sign-in was started in this browser, so this one cannot go on - sign in again with your "
  + "password.";
export const RECOVERY_USED_UP = "The recovery code you typed is used up and will not work again.";
export function signInOver(e) {
  if (e.code === "needs_approval") return e.recoveryUsed ? `${e.message} ${RECOVERY_USED_UP}` : e.message;
  if (e.code === "start_again") return e.message;
  return e.code === "not_this_sign_in" ? OTHER_SIGN_IN : null;
}

// Until when (local time) an unfinished sign-in can be finished - the server
// ends it then (the backend's SignInStep `expires_at`).
export function finishBy(step) {
  const at = localTime(step.expires_at);
  return at ? `Finish by ${at} - after that, sign in again with your password.` : "";
}

// How many recovery codes an account has left - and, from two down, the
// advice to make new ones (the Account view does that).
const MAKE_NEW = "Make new ones - without one, a lost phone locks you out until an administrator resets your "
  + "two-step sign-in.";
export function codesLeftText(n) {
  const count = n === 0 ? "no recovery codes" : n === 1 ? "1 recovery code" : `${n} recovery codes`;
  return `You have ${count} left.${n <= 2 ? ` ${MAKE_NEW}` : ""}`;
}
