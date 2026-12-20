// The AI provider - the console's calls of it (Phase 9c, area K: K8 - PLAN_PHASE9C_BUILD.md 5.7; the answers of 5.3
// and 5.6, BD-03). Area K's own module (2.3: api.js is S4's): built from api.js's exported helpers, each answer held
// to the shape the backend gives (backend/app/api/ai_schemas.py, routes_ai_provider.py) and to what the AI provider
// view draws from it. A read of another shape is a failed read with the console's own sentence ("The server did not
// answer properly (200) ..."); a CHANGE whose answer cannot be read - the save, the key's removal, the Test call, a
// sample draft - was made all the same (the server made it before it answered): it is said as made, with what the
// view does next (UNREAD_CHANGE, C-4's rule). Every answer the backend gives passes.
// - The status (GET): whether a key is set - never the key -, when and by whom; the model and the models offered; the
//   three caps; the organisations allowed; the last Test (its `ok` and its status word agree: "ok" when Claude
//   answered, else the failure's kind); today's (UTC) drafts, settled cost and reserved worst cases; the switch and
//   the breaker; who saved it last.
// - The save (PUT) and the key's removal: every request that carries an authenticator code - a save with a new key or
//   a change of the organisations allowed, the removal (N3105) - is marked `oneTimeCode` (TR-12): after the code to
//   go on it is never sent again - that code's time is used (api.js call(), N125). A save of the model or the caps
//   alone carries no code and goes again as any request.
// - The Test call and a sample draft (K7): no code; each counted in the caps like a draft. The sample's `label` - K-g's
//   field beside 5.6 (N3376): "Simulated - not written by Claude" when the simulated provider wrote it, else null.
// A refusal of any of them is the server's own sentence (api.js ApiError). The console's call() sends a 503 with a
// Retry-After of 30 s or less once more by itself (a breaker refusal in its last 30 s: nothing was done) - nothing
// here sends anything again.
import { aBool, aCount, aRecord, aText, aTime, asShaped, change, listOf, noneOr, post, req, withCode } from "./api.js";

const P = "/api/v1/ai-provider";
export const OK = "ok";                                     // the Test's status word when Claude answered
export const CAPS = ["per_run_cap", "daily_draft_cap", "daily_cost_cap_cents"];
const PROVIDERS = ["anthropic", "simulated"];               // models.DraftProvider
// a day as the server writes one (YYYY-MM-DD) - a real one, checked as api.js's own aDay (not exported - S4's file):
// Date rolls an impossible day on ("2026-02-31" is 3 March), so it must come back as itself (K8-a-3, N3412)
const aDay = (v) => aText(v) && /^\d{4}-\d{2}-\d{2}$/.test(v) && aTime(`${v}T00:00:00Z`)
  && new Date(`${v}T00:00:00Z`).toISOString().startsWith(v);
const named = (x) => aText(x.id) && aText(x.name);
// a test: when, whether Claude answered, how long, the model, the status word - "ok" exactly when it answered (which
// holds `ok` to a boolean)
const testShaped = (t) => aRecord(t) && aCount(t.ms) && aText(t.model) && aText(t.status)
  && t.ok === (t.status === OK);
const todayShaped = (d) => aRecord(d) && aDay(d.day) && ["drafts", "cost_micro_usd", "reserved_micro_usd"]
  .every((k) => aCount(d[k]));
const statusShaped = (s) => aRecord(s) && aText(s.provider) && aBool(s.key_set) && noneOr(s.key_set_at, aTime)
  && noneOr(s.key_set_by, aText) && aText(s.model) && listOf(named)(s.models) && s.models.length > 0
  && CAPS.every((k) => aCount(s[k])) && listOf(named)(s.ticked)
  && noneOr(s.last_test, (t) => testShaped(t) && aTime(t.at)) && todayShaped(s.today)
  && aBool(s.drafts_off) && aBool(s.breaker_open) && noneOr(s.updated_at, aTime) && noneOr(s.updated_by, aText);
// a draft's gated fields (sim_schemas.DraftOut - the plan's `Draft`): `red_flags` empty when none were given
const texts = (list) => Array.isArray(list) && list.every(aText);
const draftShaped = (d) => aRecord(d) && ["subject", "sender_role", "greeting", "button_label", "sign_off"]
  .every((k) => aText(d[k])) && texts(d.paragraphs) && texts(d.red_flags);
const attemptShaped = (u) => aText(u.type) && aText(u.model) && aCount(u.input_tokens) && aCount(u.output_tokens);
// the model asked: Claude's sample names it; the simulated one asked none and may name none (K-h0's K-g-4 - N3176)
const sampleShaped = (s) => aRecord(s) && PROVIDERS.includes(s.provider)
  && (aText(s.model_asked) || (s.model_asked === null && s.provider === "simulated"))
  && noneOr(s.model_served, aText) && noneOr(s.draft, draftShaped) && listOf(attemptShaped)(s.usage)
  && aCount(s.cost_micro_usd) && aCount(s.ms)
  && ["stop_reason", "refusal_category", "error_kind", "label"].every((k) => noneOr(s[k], aText));

export const SAVE_UNREAD = "The save was sent, but the server's answer could not be read, so this page cannot tell "
  + "what was saved - it reads the AI provider again to show it.";
export const REMOVE_UNREAD = "The removal was sent, but the server's answer could not be read, so this page cannot "
  + "tell whether the key was removed - it reads the AI provider again to show it.";
export const TEST_UNREAD = "The Test call was made, but the server's answer could not be read - this page reads the AI "
  + "provider again to show the last test.";
export const SAMPLE_UNREAD = "The sample draft was asked for, but the server's answer could not be read, so it cannot "
  + "be shown - today's counts below say whether it was counted.";

// The install's AI provider as its screen shows it.
export const getAIProvider = async () => asShaped(await req(P), statusShaped);
// One save of the form: `model`, the three caps (the dollar cap in US cents), `tenant_ids` - and, only when given, a
// new `key` and the saver's `code` (the view gives them only when the save holds a new key or changed ticks). Its
// answer: the status.
export function saveAIProvider({ key, code, ...form }) {
  const body = { ...form, ...(key ? { key } : {}), ...(code ? { code } : {}) };
  return change(P, { method: "PUT", body: JSON.stringify(body), oneTimeCode: Boolean(code) }, statusShaped,
                SAVE_UNREAD);
}
// The key removed - `code`: the remover's authenticator's. Its answer: the status.
export const removeAIKey = (code) => change(`${P}/key/remove`, withCode(code), statusShaped, REMOVE_UNREAD);
// The Test call: `{ok, ms, model, status}`.
export const testAIKey = () => change(`${P}/test`, post({}), testShaped, TEST_UNREAD);
// A sample draft - with `model` (one offered; none: the saved one), or the simulated provider's when `use` is
// "simulated" (offered by name, never used silently - decision 15).
export function sampleDraft({ model, use } = {}) {
  const body = { ...(model ? { model } : {}), ...(use === "simulated" ? { use } : {}) };
  return change(`${P}/sample`, post(body), sampleShaped, SAMPLE_UNREAD);
}
// Whether the simulated provider wrote a sample: its own `provider`, or the server's label - either says so (the safe
// side: a draft Claude did not write is never shown as Claude's).
export const isSimulated = (sample) => sample.provider === "simulated" || sample.label !== null;
