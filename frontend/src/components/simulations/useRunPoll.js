import { useCallback, useEffect, useRef, useState } from "react";
import { useLatest } from "../../hooks.js";
import { getTrace } from "../../simApi.js";

// The ONE poll of a sent run's page (Phase 9c, R10-c; decision 23 (1); SR-02): what comes of a run, read again while it
// comes. Every read of the page that follows the run goes on this one timer, never on a second: the live trace, and
// what is given in `more` - {name: (tenantId, runId) => a promise}, a constant of its module (CC-b's run explanation).
// - A round asks for all of them at once; the next is asked POLL_MS after the last answer of this one came: one round
//   at a time, however slow the server is.
// - Only while the run is running and the page is visible: hidden, nothing is asked; shown again, at once. A run that
//   has ended is read once. (The server counts no poll as activity: a console left on this page still signs out.)
// - A round whose trace says the run ended is drawn, then the poll stops and `onEnded` tells the page, which reads the
//   run again: its new status reads the ended run here once more.
// - A failed read is told by its name in `failed`, and what it answered last stays in `answers`; the next round is
//   asked as before - later when the server says so (Retry-After). A refusal that asking again cannot change - signed
//   out, not allowed any more, the run deleted - stops the poll: `ask()` asks again.
// - `ask()`: at once - after an Open, so that it shows now; while a round is on its way, right after it.
// - What was asked for a status the run no longer has, or a view that is gone, is never drawn (hooks.js useLatest).
// Answers {answers: {trace, ...}, failed: {trace, ...}, live, ask} - `live`: another round comes by itself.
export const POLL_MS = 2_500;
const NOTHING_CHANGES_IT = [401, 403, 404];
const visible = () => document.visibilityState === "visible";
const NO_MORE = {};

export function useRunPoll({ tenantId, run, more = NO_MORE, onEnded }) {
  const latest = useLatest();
  const [state, setState] = useState({ answers: {}, failed: {}, stopped: false });
  const given = useRef(null);
  given.current = { more, onEnded };
  const start = useRef(null);                              // starts a round of the poll that is on now
  const { id } = run;
  const running = run.status === "running";

  useEffect(() => {
    let timer = null;
    let wanted = true;                                     // a round is still to come by itself
    let asking = false;
    let again = false;                                     // one was asked for while one was on its way

    async function round() {
      clearTimeout(timer);
      wanted = true;
      if (asking) again = true;
      if (asking || !visible()) return;                    // hidden: asked when it is shown again
      asking = true;
      again = false;
      const current = latest();
      const reads = { trace: getTrace, ...given.current.more };
      const names = Object.keys(reads);
      const came = await Promise.allSettled(names.map(async (name) => reads[name](tenantId, id)));
      asking = false;
      if (!current()) return;
      const { value: trace, reason: failure } = came[0];
      const ended = running && Boolean(trace) && trace.status !== "running";
      wanted = again || (running && !ended && !NOTHING_CHANGES_IT.includes(failure?.status));
      const stopped = !wanted;
      const of = (status, key) => Object.fromEntries(names.map((name, i) => [name, came[i]])
        .filter(([, r]) => r.status === status).map(([name, r]) => [name, r[key]]));
      setState((was) => ({ answers: { ...was.answers, ...of("fulfilled", "value") }, failed: of("rejected", "reason"),
                           stopped }));
      // the longest wait any of the round's reads was told
      const told = Math.max(...came.map((r) => r.reason?.retryAfter || 0)) * 1000;
      if (wanted) timer = setTimeout(round, again ? 0 : Math.max(POLL_MS, told));
      if (ended) given.current.onEnded();
    }

    const onVisible = () => { if (visible() && wanted) round(); };
    start.current = round;
    document.addEventListener("visibilitychange", onVisible);
    round();
    return () => {
      latest();                                            // a round on its way is of what this no longer shows
      clearTimeout(timer);
      start.current = null;
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [tenantId, id, running, latest]);

  const ask = useCallback(() => { start.current?.(); }, []);
  return { answers: state.answers, failed: state.failed, live: running && !state.stopped, ask };
}
