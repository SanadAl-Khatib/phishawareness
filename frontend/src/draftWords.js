// A draft's words (Phase 9c, R10-a) - what the AI provider view (K8's sample draft) and a run's draft (R10) both say of
// one, in one place: each kind of failure in the server's own sentence, why a draft is not ready, its red flags in one
// line, the model's name, its cost and its time. No component, no request: both views import it.

// errors.py KINDS: what each kind of failure means, as the console shows it - pinned by the view's test
export const FAILURES = {
  no_key: "No Claude key is set - a super administrator enters one on the AI provider screen.",
  key_unreadable: "The saved Claude key cannot be read with this server's key - enter it again.",
  environment: "This server's environment sets ANTHROPIC_CUSTOM_HEADERS, which would add headers to every request to "
    + "Claude - unset it and start the server again.",
  busy: "Every worker that calls Claude is busy - try again in a few minutes.",
  bad_request: "Claude refused the request (an invalid request, or a spend limit set in the Console).",
  authentication: "Claude refused the key - check it in the Console and enter it again.",
  billing: "Claude refused the request for billing - check the account's credit in the Console.",
  permission: "The key may not make this request - check its workspace and its models in the Console.",
  not_found: "Claude does not offer this model to the key's organisation.",
  rate_limited: "Claude's rate limit is reached - try again in a minute.",
  spend_limit: "The account's spend limit is reached - raise it in the Console, or wait until it resets.",
  redirect: "Claude's address answered with a redirect, which is never followed - nothing was sent anywhere else.",
  http: "Claude answered with an error.",
  server: "Claude's service had an error - try again later.",
  overloaded: "Claude is overloaded - try again in a few minutes.",
  timeout: "Claude did not answer in time.",
  network: "Claude could not be reached - check this PC's internet connection.",
  answer: "Claude's answer could not be read.",
};
// the kinds with no answer of Anthropic's: this PC's own, before anything is sent, no connection, and no answer in time -
// where nobody knows whether it was reached (errors.py, pinned by the view's test) - so none says that it was (F-d)
export const UNANSWERED = ["no_key", "key_unreadable", "environment", "busy", "network", "timeout"];
// claude.py's reasons a draft that came back is not ready (MAX_TOKENS, OTHER_STOP, NO_TEXT, NOT_JSON) - pinned
export const NOT_READY = {
  max_tokens: "Claude stopped at its token limit before the draft was finished.",
  stop_reason: "Claude stopped before the draft was finished.",
  no_text: "Claude's answer held no text.",
  not_json: "Claude's answer was not a draft in the form asked for.",
};
const GATE = "gate_";                       // gate.GateFailed.kind: gate_<rule>[:<field>]

// why a draft is not ready: a refusal (its category), the output gate (its rule), a stop, a failed call - or the
// simulated provider's own (`simulated`) refused by the gate (never seen: its drafts are fixed and pass it), said as
// its
export function notReady(draft, simulated) {
  const kind = draft.error_kind;
  if (simulated) return `The simulated draft could not be made${kind ? ` (${kind})` : ""}.`;
  if (draft.stop_reason === "refusal") {
    const category = draft.refusal_category;
    return `Claude declined to write this draft${category ? ` (its category: ${category})` : ""}.`;
  }
  if (kind && kind.startsWith(GATE)) {
    return `The output gate refused Claude's draft (${kind.slice(GATE.length)}) - a draft it refuses is never shown or `
      + "sent.";
  }
  return NOT_READY[kind] || FAILURES[kind] || "Claude's draft was not ready.";
}

// A draft's red flags in one line. A flag comes with a stop of its own or without: each loses what it ends with, so the
// line has no ".;" and no ".." of its joining's making (the key sitting's finding); "" when none has words.
const ENDS = /[\s.,;\u2026\u3002\uff0e]+$/;            // with the ellipsis and the CJK and full-width stops
export function redFlagsLine(flags) {
  const line = flags.map((flag) => flag.trim().replace(ENDS, "")).filter(Boolean).join("; ");
  return line && `Its red flags: ${line}${/[!?]$/.test(line) ? "" : "."}`;
}

// a model by its name: "claude-sonnet-5-5" is Claude Sonnet 5.5, "claude-opus-5" - a fallback may serve one - Claude
// Opus 5; an id of any other form is shown as it is
const MODEL = /^claude-([a-z])([a-z]*)-(\d{1,2})(?:-(\d{1,2}))?$/;
export function modelName(id) {
  const found = MODEL.exec(id);
  return found ? `Claude ${found[1].toUpperCase()}${found[2]} ${found[3]}${found[4] ? `.${found[4]}` : ""}` : id;
}

// money in millionths of a US dollar (the API's), in dollars - the day's to the cent, one call's to a hundredth of one
export const usd = (micro, places = 2) => `$${(micro / 1_000_000).toFixed(places)}`;
export const took = (ms) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
