// What the screens of two-step sign-in share (Phase 6b).
import { localDate, localDateTime, localTime } from "./time.js";

const WRONG_RECOVERY_CODE = "That recovery code is not right - check it and type it again.";

// Is what was typed an authenticator app's code - six digits (any script's,
// spaces aside), as the server tells the two kinds apart? Anything else typed
// where either kind is taken is a recovery code.
export const looksLikeAppCode = (typed) => /^\p{Nd}{6}$/u.test(typed.replace(/\s/g, ""));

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
