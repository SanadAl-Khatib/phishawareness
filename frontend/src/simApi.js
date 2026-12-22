// The local runs - the console's calls of them (Phase 9c, R10 - PLAN_PHASE9C_BUILD.md section 7; BD-03): an
// organisation's small simulations, sent to the demo inbox on this PC. R10's own module (2.3: api.js is S4's): built
// from api.js's exported helpers, each answer held to the shape the backend gives (backend/app/api/sim_schemas.py,
// sim_runs.py) and to what the Simulations page draws from it. A read of another shape is a failed read with the
// console's own sentence ("The server did not answer properly (200) ..."); a CHANGE whose answer cannot be read - a
// run made, a draft, an approval, a send, a halt, a completion - was made all the same (the server made it before it
// answered): it is said as made, and the page reads the run again (UNREAD_CHANGE, C-4's rule).
// - The context (what a run's form needs): whether the super administrator allowed the organisation, its company
//   profile, its events, and the people a run may have now (not said by a server older than F-b). The list: each run's
//   name, tier, vector, status and number of people.
// - A run: who and when at each step, its people with the tier each is sent, its drafts - the oldest first, each with
//   whether a fallback model served it (`rescued`, N3462) and its preview, the draft in our frame as one person will
//   receive it (N3463; null once the run is sent) - and the kept drafts on offer. A ready or an approved draft always
//   has its content. A run's answer is held to the run asked for.
// - Every change answers the run as it is after it. A draft is one synchronous request - Claude writes meanwhile.
// - The demo inbox (R10-b): a sent run's messages, one a person, each with its own traced link - the only address of
//   the console that comes from an answer and is pressed, so it is held to the ONE shape the server writes
//   (sim_runs.message_link: this PC's own landing page and a rid of 22 characters - SR-14; React 18 draws a
//   `javascript:` address as it is). One link of another shape and the whole answer is refused: no link is drawn. None
//   (null: a target with no rid, N3214) is a message whose button leads nowhere. Open and Report (R8) stand in for the
//   person: each answers that message.
// - The live trace (R10-c; R9): each person's signals and depth. It is polled (simulations/useRunPoll.js): the server
//   counts no poll as activity.
// A refusal of any of them is the server's own sentence (api.js ApiError).
import {
  aBool, aCount, aNumber, aRecord, aText, aTime, asShaped, change, listOf, noneOr, post, req,
} from "./api.js";

const S = (tid) => `/api/v1/tenants/${tid}/sim`;
const R = (tid, id) => `${S(tid)}/runs/${id}`;
const STATUSES = ["draft", "scheduled", "running", "completed", "halted"];          // models.CampaignStatus
const KINDS = ["main", "tier2_fallback"];                                           // models.DraftKind
const PROVIDERS = ["anthropic", "simulated"];                                       // models.DraftProvider
export const WRITTEN = ["ready", "approved"];                                       // a draft with content (N3325)
const DRAFT_STATUSES = [...WRITTEN, "refused", "failed"];                           // models.DraftStatus

const every = (o, keys, shaped) => keys.every((k) => shaped(o[k]));
const textList = (list) => Array.isArray(list) && list.every(aText);
const maybeText = (v) => noneOr(v, aText);
const maybeTime = (v) => noneOr(v, aTime);
const named = (o) => every(o, ["id", "name", "vector"], aText) && aCount(o.tier) && STATUSES.includes(o.status)
  && aTime(o.created_at) && maybeTime(o.sent_at);

const contextShaped = (c) => aRecord(c) && aBool(c.ticked)
  && noneOr(c.profile, (p) => aRecord(p) && every(p, ["org_name", "industry", "locale", "sending_domain"], aText))
  && listOf((e) => aText(e.id) && aText(e.title) && maybeTime(e.event_date))(c.events) && noneOr(c.per_run_cap, aCount);
const rowsShaped = listOf((r) => named(r) && aCount(r.people));

const contentShaped = (d) => aRecord(d) && every(d, ["subject", "sender_role", "greeting", "button_label", "sign_off"],
  aText) && textList(d.paragraphs) && textList(d.red_flags);
const framed = (p) => every(p, ["full_name", "sender_name", "sender_address", "subject"], aText)
  && aRecord(p.body) && every(p.body, ["greeting", "button_label", "sign_off"], aText) && textList(p.body.paragraphs);
const previewShaped = (p) => aRecord(p) && framed(p);
const draftShaped = (d) => aText(d.id) && KINDS.includes(d.kind) && aCount(d.tier) && PROVIDERS.includes(d.provider)
  && DRAFT_STATUSES.includes(d.status) && aCount(d.cost_micro_usd) && noneOr(d.elapsed_ms, aCount)
  && every(d, ["model_asked", "model_served", "stop_reason", "refusal_category", "error_kind", "approved_by"],
           maybeText)
  && (WRITTEN.includes(d.status) ? contentShaped(d.content) : noneOr(d.content, contentShaped))
  && aTime(d.created_at) && aText(d.created_by) && maybeTime(d.kept_from_at) && maybeTime(d.approved_at)
  && aBool(d.rescued) && noneOr(d.preview, previewShaped);
const runShaped = (r) => aRecord(r) && named(r) && maybeText(r.department)
  && listOf((p) => every(p, ["employee_id", "full_name", "department"], aText) && aCount(p.effective_tier))(r.people)
  && aText(r.created_by) && every(r, ["sent_by", "halted_by", "completed_by"], maybeText)
  && every(r, ["halted_at", "completed_at", "drafting_since"], maybeTime) && listOf(draftShaped)(r.drafts)
  && listOf((k) => aText(k.id) && KINDS.includes(k.kind) && aTime(k.approved_at))(r.kept);
const theRun = (id) => (r) => runShaped(r) && r.id === id;

// a message's link (SR-14): http://127.0.0.1:<port> or http://[::1]:<port> - a port 1-65535, no leading zero, as
// sim_runs.LANDING_FORM -, then /sim/l?rid= and the rid's 22 characters, and nothing after it
const LANDING_LINK = /^http:\/\/(?:127\.0\.0\.1|\[::1\]):([1-9]\d{0,4})\/sim\/l\?rid=[A-Za-z0-9_-]{22}$/;
const aLandingLink = (v) => {
  const found = aText(v) ? LANDING_LINK.exec(v) : null;
  return found !== null && Number(found[1]) <= 65535;
};
const messageShaped = (m) => aRecord(m) && every(m, ["id", "employee_id"], aText) && framed(m)
  && noneOr(m.link, aLandingLink) && aBool(m.simulated) && aTime(m.sent_at)
  && every(m, ["kept_from_at", "opened_at", "reported_at"], maybeTime);
const theMessage = (mid) => (m) => messageShaped(m) && m.id === mid;
const aShare = (v) => aNumber(v) && v >= 0 && v <= 1;
const traceShaped = (id) => (t) => aRecord(t) && t.run_id === id && STATUSES.includes(t.status) && aTime(t.as_of)
  && listOf((p) => every(p, ["employee_id", "full_name"], aText)
    && every(p, ["sent_at", "opened_at", "clicked_at", "field_focus_at", "typed_at", "submitted_at", "reported_at"],
             maybeTime)
    && noneOr(p.longest_stay_s, aCount) && aNumber(p.compromise_depth) && aShare(p.penetration_ratio))(t.people);

const unread = (made, tell, again = "the run") => `${made}, but the server's answer could not be read, so this page `
  + `cannot tell ${tell} - it reads ${again} again to show it.`;
export const CREATE_UNREAD = "The run was asked for, but the server's answer could not be read - the list below, read "
  + "again, says whether it was made.";
export const DRAFT_UNREAD = unread("The draft was asked for", "what came of it");
export const APPROVE_UNREAD = unread("The approval was asked for", "whether the draft is approved");
export const SEND_UNREAD = unread("The send was asked for", "whether the run is running");
export const HALT_UNREAD = unread("The halt was asked for", "whether the run stopped");
export const COMPLETE_UNREAD = unread("The completion was asked for", "whether the run ended");
export const OPEN_UNREAD = unread("The open was asked for", "whether it was recorded", "the inbox");
export const REPORT_UNREAD = unread("The report was asked for", "whether it was recorded", "the inbox");

export const getRunContext = async (tid) => asShaped(await req(`${S(tid)}/context`), contextShaped);
export const listRuns = async (tid) => asShaped(await req(`${S(tid)}/runs`), rowsShaped);
export const getRun = async (tid, id) => asShaped(await req(R(tid, id)), theRun(id));
// A new run: {name, tier, vector} and its audience - `department`, or `employee_ids`, one of the two.
export const createRun = (tid, run) => change(`${S(tid)}/runs`, post(run), runShaped, CREATE_UNREAD);
// A draft: {use: "claude", events: [id], kind?}, {use: "simulated", kind?} or {use: "kept", draft: id}. No `kind`:
// every kind the run's people are sent now.
export const draftRun = (tid, id, body) => change(`${R(tid, id)}/draft`, post(body), theRun(id), DRAFT_UNREAD);
// ONE draft approved, by its id (SR-04).
export const approveDraft = (tid, id, draft) => change(`${R(tid, id)}/approve`, post({ draft }), theRun(id),
                                                       APPROVE_UNREAD);
// The send - `authorized`: the person's own tick, as they left it; `drafts`: the ids of the approved drafts the page
// shows - the server refuses a send that would take others (approved by someone else since: F-b).
export const sendRun = (tid, id, authorized, drafts) => change(`${R(tid, id)}/send`, post({ authorized, drafts }),
                                                               theRun(id), SEND_UNREAD);
export const haltRun = (tid, id) => change(`${R(tid, id)}/halt`, { method: "POST" }, theRun(id), HALT_UNREAD);
export const completeRun = (tid, id) => change(`${R(tid, id)}/complete`, { method: "POST" }, theRun(id),
                                               COMPLETE_UNREAD);
// The demo inbox, by the people's names - none before the send - and its Open and Report, each recorded once
export const getMessages = async (tid, id) => asShaped(await req(`${R(tid, id)}/messages`), listOf(messageShaped));
const standIn = (what, said) => (tid, id, mid) => change(`${R(tid, id)}/messages/${mid}/${what}`, post({}),
                                                         theMessage(mid), said);
export const openMessage = standIn("open", OPEN_UNREAD);
export const reportMessage = standIn("report", REPORT_UNREAD);
export const getTrace = async (tid, id) => asShaped(await req(`${R(tid, id)}/trace`), traceShaped(id));
