// A local run's words and where it stands (Phase 9c, R10-a - PLAN_PHASE9C_BUILD.md section 7) - no component, no
// request: what the Simulations page's parts read from a run (simApi.js), in one place.
// Whose draft a person gets is the send's own rule (sim_runs._kind; decision 4 (1), N3120): a Tier 3 run's person sent
// Tier 2 - no manager on file - the Tier 2 draft; everyone else the run's own. A kind's newest draft is of its drafts
// with content: an attempt Claude refused, or one that failed, is no draft of it (N3325).
import { WRITTEN } from "../../simApi.js";

export const PEOPLE_MAX = 10;                               // sim_runs.MAX_PEOPLE - pinned by the page's test
export const EVENTS_MAX = 10;                               // prompt.EVENTS_MAX - pinned
export const TIERS = { 1: "Tier 1 - generic", 2: "Tier 2 - role-based", 3: "Tier 3 - manager impersonation" };
// sim_schemas.LOCAL_VECTORS - pinned; what each link opens (sim_landing.py)
export const VECTORS = { credential_harvest: "Credential harvest", link_only: "Link only" };
export const VECTOR_HINT = { credential_harvest: "The link opens a page with a form; nothing typed in it is sent.",
                             link_only: "The link opens the teaching page at once, with no form." };
// what is simulated, said on the list and on each run
export const SIMULATED_RUN = "A run is a small phishing exercise on made-up people. Its emails go to the demo inbox on "
  + "this PC - none is sent by email - and their link opens our own landing page on this PC.";

export const names = (people) => people.map((p) => p.full_name).join(", ");

// People of one name in a run are told apart by a number after it - "Dana Khalil (1)", "(2)" - the same wherever they
// are shown: by their ids' order, as the server orders a run (name, then id). `all`: whom they are numbered among -
// everyone the page has seen in the run (RunView.jsx) -, so that one keeps the number when the other is gone. As the page
// reads: two names a space apart are one.
const plain = (name) => name.trim().replace(/\s+/g, " ");
export function numbered(list, all = list) {
  return list.map((p) => {
    const ids = [...new Set(all.filter((x) => plain(x.full_name) === plain(p.full_name)).map((x) => x.employee_id))];
    return ids.length > 1 ? { ...p, full_name: `${p.full_name} (${ids.sort().indexOf(p.employee_id) + 1})` } : p;
  });
}
// ... and in the picker, where nobody is in a run yet, by their address: whether another of `people` has their name
export const hasNamesake = (person, people) => people.some((x) => x.id !== person.id
  && plain(x.full_name) === plain(person.full_name));
export const vectorWords = (vector) => vector.replace(/_/g, " ");

const MAIN = "main";
export const TIER2 = "tier2_fallback";
export const kindFor = (run, person) => (run.tier === 3 && person.effective_tier === 2 ? TIER2 : MAIN);

// Where a run stands: its kinds of draft - those its people are sent, and any it has a draft of - each with its people,
// its newest draft (`written`) and the attempt after it that came to none (`failed`); the step it waits for; and the
// people whose kind has no draft yet. The step: "empty" - nobody is left in it, so the server refuses a draft and a
// send alike; "approve" - a draft someone is sent now waits; "draft" - none is approved; "missing" - one is, and
// another kind has none; "send". Once it is no draft any more, its status.
export function progress(run) {
  const kinds = [MAIN, TIER2].map((kind) => {
    const drafts = run.drafts.filter((d) => d.kind === kind);                       // the oldest first
    const isWritten = (d) => WRITTEN.includes(d.status);
    const last = drafts[drafts.length - 1] || null;
    return { kind, people: run.people.filter((p) => kindFor(run, p) === kind),
             written: drafts.filter(isWritten).pop() || null, failed: last && !isWritten(last) ? last : null };
  }).filter((k) => k.people.length || k.written || k.failed);
  const missing = kinds.filter((k) => !k.written).flatMap((k) => k.people);
  // a ready draft with no preview is of a kind nobody is sent now (N3463): it holds nothing up
  const waits = kinds.some((k) => k.written && k.written.status === "ready" && k.written.preview);
  const approved = kinds.some((k) => k.written && k.written.status === "approved");
  const step = run.status !== "draft" ? run.status : !run.people.length ? "empty" : waits ? "approve"
    : !approved ? "draft" : missing.length ? "missing" : "send";
  return { kinds, missing, step };
}

// The ids of the drafts a send is pressed for: each kind's newest, once approved, of the kinds somebody is sent NOW - a
// draft's `preview` says so (N3463), as the send takes them (F-b's N3580).
export const shownDrafts = (run) => progress(run).kinds.map((k) => k.written)
  .filter((d) => d && d.preview && d.status === "approved").map((d) => d.id);

// What a refused request to draft still stands for: {kind} (undefined: every kind the run needs), or null once each
// kind it asked for has a newer draft than when it was refused, whoever's - another request's, read since, or its own,
// whose answer was lost: nothing is offered in the place of a draft that is there, and its line goes. `refused`: {kind,
// over} - `over`: each kind's draft as it was asked (`newest`).
export const newest = (kinds) => Object.fromEntries(kinds.map((k) => [k.kind, k.written?.id]));
export function standing(refused, kinds) {
  if (!refused) return null;
  const asked = kinds.filter((k) => (refused.kind ? k.kind === refused.kind : k.people.length > 0));
  const left = asked.filter((k) => k.written?.id === refused.over[k.kind]);
  if (!left.length) return null;
  return { kind: refused.kind || (left.length < asked.length ? left[0].kind : undefined) };
}

// Whether Claude's last attempt at a draft of this run - of any kind - came to none (`run.drafts`: the oldest first): a
// kind with no draft is still offered the simulated and the kept ones then, whatever was used for the other since.
export function cameToNone(run) {
  const own = run.drafts.filter((d) => d.provider !== "simulated" && !d.kept_from_at).pop();
  return Boolean(own) && !WRITTEN.includes(own.status);
}

// The kind of draft a simulated or a kept one is offered for, once Claude's is not ready: the one asked for; else, with
// one kind written, the one that has none, or whose newest attempt failed; else (undefined) every kind the run needs -
// a Tier 3 run whose own draft failed has no second call made (N3464), so its two are offered at once.
export function offeredKind(kinds, asked) {
  if (asked || !kinds.some((k) => k.written)) return asked;
  const lacking = kinds.filter((k) => !k.written);
  const failed = lacking.length ? lacking : kinds.filter((k) => k.failed);
  return failed.length === 1 ? failed[0].kind : undefined;
}

// A draft is being written for the run now, by another request: its slot taken, not stale (caps.STALE), and not taken more
// than a minute from now (caps.AHEAD): the PC's clock was put back since, and the server counts that slot as free too.
export const STALE_MS = 5 * 60_000;
export const AHEAD_MS = 60_000;
export function isDrafting(run) {
  if (run.drafting_since === null || run.drafting_since === undefined) return false;
  const age = Date.now() - Date.parse(run.drafting_since);
  return age < STALE_MS && age >= -AHEAD_MS;
}
