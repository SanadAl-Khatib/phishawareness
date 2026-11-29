import { useCallback, useEffect, useRef, useState } from "react";
import { getSessionState, keepAlive } from "./api.js";

// While the console is open, ask the server how long the session lasts
// (GET /auth/session - asking is NOT activity, so it never keeps an
// abandoned console signed in) and say "Still there?" two minutes before the
// idle end (WCAG 2.2.1). Times are the SERVER's: its answer carries `now`, so
// a browser clock that is off cannot let the session end unwarned. A 401 from
// any question signs the console out through api.js, saying why.
// The question names this tab's account as every request with a session does
// (api.js, N1005): the server then never answers it with another account's
// session details - it refuses (409), and the tab stops as for another
// account. An answer for another account (a server without that rule) is
// still heard below as `onOtherAccount`.
export const POLL_MS = 60_000;          // the usual question
export const WARN_MS = 2 * 60_000;      // "Still there?" this long before the idle end
export const IDLE_MS = 30 * 60_000;     // what staying gives (the backend's sessions.IDLE)
const WARNING_POLL_MS = 15_000;         // while it shows: hear another tab's "stay" soon
const AFTER_END_MS = 1_000;             // ask just after the end, to hear it at once
const RETRY_MIN_MS = 5_000;             // a question that got no answer is not repeated sooner

const sameAccount = (a, b) => a.toLowerCase() === b.toLowerCase();
const DETAILS = ["role", "tenant_id", "department_scope"];

// The answer's instants on the server's clock, and how far ahead of this
// browser's clock that is.
function readTimes(answer) {
  const skew = Date.parse(answer.now) - Date.now();
  return {
    idle: Date.parse(answer.idle_until),
    end: Date.parse(answer.signed_in_until),
    skew: Number.isFinite(skew) ? skew : 0,
    idleUntil: answer.idle_until,
    signedInUntil: answer.signed_in_until,
  };
}

// Staying could help only when the idle end comes before the 8-hour end.
const warns = (t, now) => t.idle <= t.end && now >= t.idle - WARN_MS && now < t.idle;

function nextQuestion(t, now) {
  const waits = [POLL_MS];
  const ending = Math.min(t.idle, t.end);
  if (Number.isFinite(ending)) waits.push(Math.max(0, ending - now) + AFTER_END_MS);
  if (t.idle <= t.end && now < t.idle - WARN_MS) waits.push(t.idle - WARN_MS - now);
  if (warns(t, now)) waits.push(WARNING_POLL_MS);
  return Math.min(...waits);
}

// `account`: the signed-in profile while the console shows (null otherwise).
// `onOtherAccount`: this browser now answers for ANOTHER account (signed in
// in another tab - one cookie per browser). `onDetails(fresh)`: the same
// account's role / organisation / department as the server has them now,
// when they differ from `account` - e.g. a new department, which signs no one
// out (review FX10); a 403 (a department viewer whose department was taken
// away) comes as `department_scope: null`. Returns {times, warning, stay}:
// `times` as readTimes (null until the first answer), `warning` true while
// "Still there?" should show, `stay()` the keepalive (throws an ApiError).
export function useSessionWatch(account, onOtherAccount, onDetails) {
  const [state, setState] = useState({ times: null, warning: false });
  const other = useRef(onOtherAccount);
  other.current = onOtherAccount;
  const details = useRef(onDetails);
  details.current = onDetails;
  const shown = useRef(account);         // the details on screen now (the effect keys on the email)
  shown.current = account;
  const take = useRef(null);            // hands an answer to the running watch
  const email = account?.email || null;

  useEffect(() => {
    if (!email) return undefined;
    let live = true;
    let timer = null;
    let asked = 0;
    let known = null;                   // the last answer's times
    const settle = (answer) => {
      clearTimeout(timer);
      if (typeof answer?.email !== "string") {       // not an answer this console can read
        timer = setTimeout(ask, POLL_MS);
        return;
      }
      if (!sameAccount(answer.email, email)) {
        live = false;
        other.current();
        return;
      }
      const onScreen = shown.current;
      if (onScreen && DETAILS.some((k) => (answer[k] ?? null) !== (onScreen[k] ?? null))) {
        details.current({ ...onScreen, ...Object.fromEntries(DETAILS.map((k) => [k, answer[k] ?? null])) });
      }
      const times = readTimes(answer);
      const now = Date.now() + times.skew;
      known = times;
      setState({ times, warning: warns(times, now) });
      timer = setTimeout(ask, nextQuestion(times, now));
    };
    async function ask() {
      const mine = ++asked;
      clearTimeout(timer);
      let answer;
      try {
        answer = await getSessionState();
      } catch (e) {
        if (!live || mine !== asked) return;
        if (e?.status === 403 && shown.current) {      // no department any more: refused
          details.current({ ...shown.current, department_scope: null });
          return;
        }
        // No answer (a 401 has signed the console out through api.js - this
        // watch then stops). Go by the last answer: the idle end can only have
        // moved LATER, so "Still there?" still comes on time, and the next
        // question keeps to its schedule, 5 s to 60 s away (review FX11).
        if (!known) {
          timer = setTimeout(ask, POLL_MS);
          return;
        }
        const now = Date.now() + known.skew;
        setState({ times: known, warning: warns(known, now) });
        timer = setTimeout(ask, Math.max(RETRY_MIN_MS, Math.min(POLL_MS, nextQuestion(known, now))));
        return;
      }
      if (live && mine === asked) settle(answer);
    }
    take.current = (answer) => {
      if (!live) return;
      asked += 1;                       // a question still on its way is older than this answer
      settle(answer);
    };
    ask();
    const onVisible = () => { if (document.visibilityState === "visible") ask(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      live = false;
      clearTimeout(timer);
      take.current = null;
      document.removeEventListener("visibilitychange", onVisible);
      setState({ times: null, warning: false });
    };
  }, [email]);

  const stay = useCallback(async () => {
    const give = take.current;          // THIS watch: by the answer, another account may have one (FX12)
    const answer = await keepAlive();
    give?.(answer);
  }, []);

  return { ...state, stay };
}
