import React, { useCallback, useEffect, useId, useRef, useState } from "react";
import { NOT_RESENT, UNREAD_CHANGE, listOrganisations } from "../api.js";
import { getAIProvider, isSimulated, removeAIKey, sampleDraft, saveAIProvider, testAIKey } from "../aiApi.js";
import { holdSecret } from "../away.js";
import { useLatest } from "../hooks.js";
import { localDateTime } from "../time.js";
import { refusalText } from "../twoStep.js";
import DraftFrame from "./DraftFrame.jsx";
import { dayOf } from "./SignInCountries.jsx";

// The AI provider (Phase 9c, K8 - PLAN_PHASE9C_BUILD.md 5.7; the answers of 5.3 and 5.6 - aiApi.js): the install's
// Claude key, the model, the caps and the organisations allowed - the super administrator's, with no organisation
// open as with one (App shows it to them alone; the server refuses anyone else).
// - The status: the provider; whether a key is set, when and by whom - never the key; the last Test; today's (UTC)
//   drafts and estimated spend against the caps, with what calls in flight hold; the switch AI_DRAFTS and the breaker;
//   who saved it last.
// - The form (not a <form>: the key field sits in none, as GoPhish's - a browser's password manager offers to save a
//   password field's value when its form is sent, and ignores autocomplete="off" on one - SR-11): the provider,
//   fixed; the model; the key - a password field the password managers leave alone (new-password, their own ignore
//   attributes, no spell check or capitals), write-only: empty whatever is saved, "(set - leave blank to keep)",
//   emptied after a save, and a key typed and not yet saved is dropped at a return from the browser's cache (away.js
//   holdSecret - G1b). The field is UNCONTROLLED (N3410, the fourth adversarial check's K8-a-2): React writes a
//   controlled input's value into its value attribute, so the key would be in the page's HTML - DevTools, a saved
//   copy, a CSS attribute selector -; the key lives in the field's value property alone, read through its ref at the
//   save and emptied by setting that property, and the view keeps only whether one is typed; the three caps
//   (provider.py's bounds, N3106 with N3371: the dollar cap from $2.00, as one draft's worst case is about $1.10 -
//   caps.py); the organisations allowed, a tick each from the super
//   administrator's own list (api.listOrganisations - it may fail where an organisation's secrets cannot be read:
//   then those allowed now are said and kept as they are, K-c's found item); the authenticator code
//   (one-time-code), asked when the save holds a new key or a change of the ticks, and for the removal (N3105) - a
//   save of the model or the caps alone sends none. Save; Remove the key (the code, then a confirm).
// - Test (K7): one tiny call with the saved model - Claude answered, or the kind it failed by (errors.py's sentence).
//   Sample draft (decision 38's smoke call, N3104): with the model chosen for it; the draft in our frame
//   (DraftFrame) with the models asked and served, each attempt, the estimated cost, the time and its red flags;
//   when Claude's draft is not ready - a refusal, a stop, the output gate, a failed call, or the call refused - why,
//   and the simulated draft OFFERED (decision 15: never used silently), labelled "Simulated - not written by Claude".
//   Both counted in the caps: the status is read again after each.
// Every refusal is the server's own sentence; a change whose answer cannot be read is said as made and the status
// read again (aiApi.js). One request at a time: each handler refuses while another is on its way. Built from the
// console's own parts (A1: its accessibility is Phase 10's).

// provider.py BOUNDS (N3106; the dollar cap's floor N3371) - pinned by the view's test
export const BOUNDS = { per_run_cap: [1, 10], daily_draft_cap: [1, 200], daily_cost_cap_cents: [200, 2000] };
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
// claude.py's reasons a draft that came back is not ready (MAX_TOKENS, OTHER_STOP, NO_TEXT, NOT_JSON) - pinned
export const NOT_READY = {
  max_tokens: "Claude stopped at its token limit before the draft was finished.",
  stop_reason: "Claude stopped before the draft was finished.",
  no_text: "Claude's answer held no text.",
  not_json: "Claude's answer was not a draft in the form asked for.",
};
const GATE = "gate_";                       // gate.GateFailed.kind: gate_<rule>[:<field>]

const CODE_FIRST = "A new key, or a change of the organisations allowed, needs the code your authenticator app shows "
  + "now - type it below.";
const CODE_TO_REMOVE = "Removing the key needs the code your authenticator app shows now - type it below.";
const REMOVE_ASK = "Remove the Claude key? No call to Claude is made until a new key is saved.";
const SAVED = "Saved.";
const SAVED_KEY = "Saved. The new key is stored write-only - it is never shown again.";
const REMOVED = "The key was removed. No call to Claude is made until a new key is saved.";
const KEY_DROPPED = "The key you typed was not saved, and it is not kept after the page was left - paste it again.";
const DRAFTS_ON = "Calls to Claude are allowed on this server (AI_DRAFTS is on).";
const DRAFTS_OFF = "Calls to Claude are turned off on this server (AI_DRAFTS): no draft, Test or sample draft is sent "
  + "to Claude. Its operator turns AI_DRAFTS on.";
const BREAKER_SHUT = "The breaker is closed: calls go through.";
const BREAKER_OPEN = "Claude failed three times in a row, so the breaker stops every call for five minutes.";
const WORST = "From $2.00 to $20.00. One draft's worst case is about $1.10, so a lower cap would refuse every draft.";
const CAP_WORDS = {
  per_run_cap: "People in a run: a whole number from 1 to 10.",
  daily_draft_cap: "Drafts a day: a whole number from 1 to 200.",
  daily_cost_cap_cents: "Dollars a day: an amount from $2.00 to $20.00, in dollars and cents.",
};

// money in millionths of a US dollar (the API's), in dollars - the day's to the cent, one call's to a hundredth of one
const usd = (micro, places = 2) => `$${(micro / 1_000_000).toFixed(places)}`;
const took = (ms) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
const cents = (n) => (n / 100).toFixed(2);
const failure = (kind) => FAILURES[kind] || "Claude's call failed.";
// the form's caps as typed: whole numbers in their bounds; the dollars with at most two decimals, sent in cents
function capsOf(form) {
  const values = {};
  for (const name of ["per_run_cap", "daily_draft_cap"]) {
    const text = form[name].trim();
    const [low, high] = BOUNDS[name];
    if (!/^\d+$/.test(text) || Number(text) < low || Number(text) > high) return { problem: CAP_WORDS[name] };
    values[name] = Number(text);
  }
  const dollars = form.dollars.trim();
  const [low, high] = BOUNDS.daily_cost_cap_cents;
  const amount = /^\d+(\.\d{1,2})?$/.test(dollars) ? Math.round(Number(dollars) * 100) : null;
  if (amount === null || amount < low || amount > high) return { problem: CAP_WORDS.daily_cost_cap_cents };
  values.daily_cost_cap_cents = amount;
  return { values };
}
const formOf = (s) => ({ model: s.model, per_run_cap: String(s.per_run_cap), daily_draft_cap: String(s.daily_draft_cap),
                         dollars: cents(s.daily_cost_cap_cents) });
// the models to choose from - the saved one too when it is no longer offered, so the list says what is saved
const modelsOf = (s) => (s.models.some((x) => x.id === s.model) ? s.models : [{ id: s.model, name: s.model },
  ...s.models]);
const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));
// why a sample's draft is not ready: a refusal (its category), the output gate (its rule), a stop, a failed call - or
// the simulated provider's own draft refused by the gate (never seen: its drafts are fixed and pass it), said as its
function notReady(s) {
  if (isSimulated(s)) return `The simulated draft could not be made${s.error_kind ? ` (${s.error_kind})` : ""}.`;
  if (s.stop_reason === "refusal") {
    return `Claude declined to write this draft${s.refusal_category ? ` (its category: ${s.refusal_category})` : ""}.`;
  }
  const kind = s.error_kind;
  if (kind && kind.startsWith(GATE)) {
    return `The output gate refused Claude's draft (${kind.slice(GATE.length)}) - a draft it refuses is never shown or `
      + "sent.";
  }
  return NOT_READY[kind] || FAILURES[kind] || "Claude's draft was not ready.";
}

export default function AIProvider() {
  const id = useId();
  const latest = useLatest();
  const latestOrgs = useLatest();                          // each read its own: a second latest() ends the first's
  const [status, setStatus] = useState(null);
  const [loadErr, setLoadErr] = useState("");
  const [statusErr, setStatusErr] = useState("");          // a read again that failed: the status shown is older
  const [orgs, setOrgs] = useState(null);
  const [orgsErr, setOrgsErr] = useState("");
  const [form, setForm] = useState(null);
  const [ticks, setTicks] = useState([]);
  const [typed, setTyped] = useState(false);              // a key is in the field (never the key itself - N3410)
  const [keyLine, setKeyLine] = useState("");              // the key typed was dropped at a return (G1b)
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState("");                    // "save" | "remove" | "test" | "sample"
  const [tested, setTested] = useState({ ok: "", failed: "" });
  const [sampleModel, setSampleModel] = useState("");
  const [sample, setSample] = useState(null);
  const [sampleErr, setSampleErr] = useState("");
  const [offer, setOffer] = useState(false);               // the simulated draft offered in Claude's place
  const keyField = useRef(null);
  const codeField = useRef(null);

  const fill = useCallback((s) => {
    setStatus(s);
    setStatusErr("");
    setForm(formOf(s));
    setTicks(s.ticked.map((t) => t.id));
    // the sample's model: the saved one when it is offered (a sample asks an offered model only)
    setSampleModel((chosen) => chosen || (s.models.some((x) => x.id === s.model) ? s.model : s.models[0].id));
  }, []);
  const load = useCallback(() => {
    const current = latest();
    setLoadErr("");
    getAIProvider().then((s) => current() && fill(s)).catch((e) => current() && setLoadErr(e.message));
  }, [latest, fill]);
  useEffect(() => { load(); }, [load]);
  const loadOrgs = useCallback(() => {
    const current = latestOrgs();
    setOrgsErr("");
    listOrganisations().then((list) => current() && setOrgs(list)).catch((e) => current() && setOrgsErr(e.message));
  }, [latestOrgs]);
  useEffect(() => { loadOrgs(); }, [loadOrgs]);
  // the status again after a change or a call - the form as typed stays. ONE WRITER of the status at a time (hooks.js
  // useLatest, audit M9; the fourth adversarial check's K8-a-1, N3411): the first read, a read again, a save's and a
  // removal's answer each take their turn from `latest` - only the newest writes, so a read again that answers after
  // a save or a removal that began later never puts back what they changed (a key, the ticks)
  const reread = () => {
    const current = latest();
    getAIProvider().then((s) => {
      if (!current()) return;
      setStatus(s);
      setStatusErr("");
    }).catch((e) => current() && setStatusErr(`The status could not be read again: ${e.message}`));
  };

  // the key field emptied: its value property - the only place the key is (N3410)
  const emptyKey = useCallback(() => {
    if (keyField.current) keyField.current.value = "";
    setTyped(false);
  }, []);
  // a key typed and not saved yet: a page the browser gives back from its cache never holds it again - it leaves the
  // field and memory at the return, and the field says so (Phase 8, G1b - away.js)
  useEffect(() => {
    if (!typed) return undefined;
    return holdSecret(() => {
      emptyKey();
      setKeyLine(KEY_DROPPED);
      return keyField.current;
    });
  }, [typed, emptyKey]);

  if (!status || !form) {
    return (
      <div className="panel fade-in">
        <div className="panel-head"><h2>The AI provider</h2></div>
        <div role="alert" className={loadErr ? "banner banner-error" : undefined}>
          {loadErr && `Couldn't load the AI provider: ${loadErr}`}
        </div>
        <div className="panel-body">
          {loadErr ? <button type="button" className="btn btn-xs" onClick={load}>Try again</button>
            : <p className="center-msg"><span className="spinner" />Loading...</p>}
        </div>
      </div>
    );
  }

  const saved = status.ticked.map((t) => t.id);
  // the organisations to tick: the list, and any allowed now that it does not hold; in the list's order
  const choices = orgs ? [...orgs, ...status.ticked.filter((t) => !orgs.some((o) => o.id === t.id))] : null;
  const ticked = choices ? choices.map((o) => o.id).filter((tid) => ticks.includes(tid)) : saved;
  const ticksChanged = !sameSet(ticked, saved);
  const nameOf = (model) => status.models.find((x) => x.id === model)?.name || model;
  const wait = busy ? true : undefined;
  const edit = (name, value) => setForm((f) => ({ ...f, [name]: value }));
  const spent = (ex) => ex.code === "wrong_code" || ex.code === NOT_RESENT || ex.code === "locked";

  async function save() {
    if (busy) return;
    setErr(""); setSaid("");
    const caps = capsOf(form);
    if (caps.problem) return setErr(caps.problem);
    const key = keyField.current?.value ?? "";          // read from the field itself, at the save (N3410)
    const coded = key !== "" || ticksChanged;            // what asks for the code (N3105)
    if (coded && !code.trim()) {
      setErr(CODE_FIRST);
      return codeField.current?.focus();
    }
    setBusy("save");
    const current = latest();                            // the status's newest writer now (N3411)
    try {
      const s = await saveAIProvider({ model: form.model, ...caps.values, tenant_ids: ticked,
                                       ...(coded ? { key, code: code.trim() } : {}) });
      emptyKey(); setKeyLine("");
      if (coded) setCode("");
      if (current()) fill(s);
      setSaid(key ? SAVED_KEY : SAVED);
    } catch (ex) {
      if (ex.code === UNREAD_CHANGE) {                   // saved, its answer unread: the key is not held on screen
        emptyKey();
        if (coded) setCode("");
        setSaid(ex.message);
        reread();
      } else {
        setErr(refusalText(ex));
        if (coded && spent(ex)) setCode("");             // each code works once
        reread();                                        // ... and the status it overtook is read again (N3411)
      }
    } finally { setBusy(""); }
  }

  async function remove() {
    if (busy) return;
    setErr(""); setSaid("");
    if (!code.trim()) {
      setErr(CODE_TO_REMOVE);
      return codeField.current?.focus();
    }
    if (!window.confirm(REMOVE_ASK)) return;
    setBusy("remove");
    const current = latest();                            // the status's newest writer now (N3411)
    try {
      const s = await removeAIKey(code.trim());
      if (current()) setStatus(s);
      setCode("");
      setSaid(REMOVED);
    } catch (ex) {
      if (ex.code === UNREAD_CHANGE) {
        setCode("");
        setSaid(ex.message);
      } else {
        setErr(refusalText(ex));
        if (spent(ex)) setCode("");
      }
      reread();
    } finally { setBusy(""); }
  }

  async function test() {
    if (busy) return;
    setTested({ ok: "", failed: "" });
    setBusy("test");
    try {
      const t = await testAIKey();
      setTested(t.ok ? { ok: `Claude answered in ${took(t.ms)} with ${nameOf(t.model)}.`, failed: "" }
        : { ok: "", failed: `The test reached Anthropic and failed (${t.status}): ${failure(t.status)}` });
      reread();
    } catch (ex) {
      setTested(ex.code === UNREAD_CHANGE ? { ok: ex.message, failed: "" } : { ok: "", failed: ex.message });
      reread();
    } finally { setBusy(""); }
  }

  async function draft(use) {
    if (busy) return;
    setSample(null); setSampleErr(""); setOffer(false);
    setBusy("sample");
    try {
      const s = await sampleDraft({ model: sampleModel, use });
      setSample(s);
      setOffer(!s.draft && !isSimulated(s));
    } catch (ex) {
      setSampleErr(ex.message);
      setOffer(ex.code !== UNREAD_CHANGE && use !== "simulated");
    } finally { setBusy(""); }
    reread();
  }

  const t = status.last_test;
  const today = status.today;
  return (
    <div className="stack fade-in">
      <div className="panel">
        <div className="panel-head"><h2>Status</h2></div>
        <div className="panel-body countries-facts">
          <p>Provider: {status.provider === "anthropic" ? "Claude, by Anthropic" : status.provider}.</p>
          <p>
            The key: {status.key_set
              ? `set${status.key_set_at ? ` on ${localDateTime(status.key_set_at)}` : ""}`
                + `${status.key_set_by ? ` by ${status.key_set_by}` : ""}.`
              : "none is set - no call to Claude can be made."}
          </p>
          <p>
            {!t ? "Not tested yet." : t.ok
              ? `Last test ${localDateTime(t.at)}: Claude answered in ${took(t.ms)} with ${nameOf(t.model)}.`
              : `Last test ${localDateTime(t.at)}: it failed (${t.status}) - ${failure(t.status)}`}
          </p>
          <p>
            Today ({dayOf(today.day)}, UTC): {today.drafts} of {status.daily_draft_cap} drafts, an
            estimated {usd(today.cost_micro_usd)} of {usd(status.daily_cost_cap_cents * 10_000)} spent
            {today.reserved_micro_usd ? `, and ${usd(today.reserved_micro_usd)} held for calls in flight` : ""}.
          </p>
          <p className={status.drafts_off ? "banner banner-error flush" : undefined}>
            {status.drafts_off ? DRAFTS_OFF : DRAFTS_ON}
          </p>
          <p className={status.breaker_open ? "banner banner-error flush" : undefined}>
            {status.breaker_open ? BREAKER_OPEN : BREAKER_SHUT}
          </p>
          {status.updated_by && (
            <p className="dim">Last saved by {status.updated_by}, {localDateTime(status.updated_at)}.</p>
          )}
          {statusErr && <p className="banner banner-error flush">{statusErr}</p>}
        </div>
      </div>

      <div className="panel">
        <div className="panel-head"><h2>Settings</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            The provider: Claude, by Anthropic - fixed. Only the organisations ticked below may draft with it, within
            the caps.
          </p>
          <div className="field">
            <label htmlFor={`${id}-model`}>Model</label>
            <select id={`${id}-model`} className="select" value={form.model}
                    onChange={(e) => edit("model", e.target.value)}>
              {modelsOf(status).map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor={`${id}-key`}>
              Claude API key{status.key_set && <> <span className="faint">(set - leave blank to keep)</span></>}
            </label>
            <input id={`${id}-key`} ref={keyField} className="input mono" type="password"
                   autoComplete="new-password" spellCheck={false} autoCapitalize="off" data-1p-ignore=""
                   data-lpignore="true" data-bwignore=""
                   placeholder={status.key_set ? "(unchanged)" : "Paste the key from the Claude Console"}
                   onChange={(e) => { setTyped(e.target.value !== ""); setKeyLine(""); }} />
            <div className="field-hint">
              Write-only: a key saved is never shown again. Only an API key is taken - it starts with sk-ant-api
              and two digits, or with sk-ant-usr-; create one under API keys in the Claude Console.
            </div>
            {keyLine && <div className="field-hint">{keyLine}</div>}
          </div>
          <div className="form-grid">
            <div className="form-field">
              <label htmlFor={`${id}-people`}>People in a run</label>
              <input id={`${id}-people`} inputMode="numeric" value={form.per_run_cap}
                     onChange={(e) => edit("per_run_cap", e.target.value)} />
              <span className="field-hint">From 1 to 10 - never more than 10, whatever is saved.</span>
            </div>
            <div className="form-field">
              <label htmlFor={`${id}-drafts`}>Drafts a day</label>
              <input id={`${id}-drafts`} inputMode="numeric" value={form.daily_draft_cap}
                     onChange={(e) => edit("daily_draft_cap", e.target.value)} />
              <span className="field-hint">From 1 to 200 - each Test and sample draft counts too; the count starts
                again at midnight UTC.</span>
            </div>
            <div className="form-field">
              <label htmlFor={`${id}-dollars`}>Dollars a day</label>
              <input id={`${id}-dollars`} inputMode="decimal" value={form.dollars}
                     onChange={(e) => edit("dollars", e.target.value)} />
              <span className="field-hint">{WORST}</span>
            </div>
          </div>
          <fieldset className="field" style={{ marginTop: 14 }}>
            <legend>The organisations allowed to draft with Claude</legend>
            {choices ? (
              choices.length ? choices.map((o) => (
                <label key={o.id} className="check">
                  <input type="checkbox" checked={ticks.includes(o.id)}
                         onChange={(e) => setTicks((now) => (e.target.checked ? [...now, o.id]
                           : now.filter((x) => x !== o.id)))} />
                  {" "}{o.name}
                </label>
              )) : <p className="faint">No organisations yet.</p>
            ) : orgsErr ? (
              <>
                <p className="banner banner-error flush">Couldn&apos;t load the organisations: {orgsErr}</p>
                <p>Allowed now: {status.ticked.length ? status.ticked.map((x) => x.name).join(", ") : "none"}.</p>
                <button type="button" className="btn btn-xs" onClick={loadOrgs}>Try again</button>
              </>
            ) : <p className="center-msg"><span className="spinner" />Loading the organisations...</p>}
          </fieldset>
          <div className="field">
            <label htmlFor={`${id}-code`}>Your code from your authenticator app</label>
            <input id={`${id}-code`} ref={codeField} className="input mono" maxLength={64} inputMode="numeric"
                   autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} />
            <div className="field-hint">
              Needed to save a new key or a change of the organisations allowed, and to remove the key - so a session
              left open cannot send the drafts elsewhere. The model and the caps are saved without it.
            </div>
          </div>
          {/* live regions present from the start: what appears in them is announced */}
          <div role="alert" className={err ? "banner banner-error flush" : undefined}>{err}</div>
          <div role="status" className={said ? "banner banner-ok flush" : undefined}>{said}</div>
          <div className="form-actions">
            <button type="button" className="btn btn-primary" onClick={save} aria-disabled={wait}>
              {busy === "save" ? "Saving..." : "Save"}
            </button>
            {status.key_set && (
              <button type="button" className="btn btn-danger" onClick={remove} aria-disabled={wait}>
                {busy === "remove" ? "Removing..." : "Remove the key"}
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="panel">
        <div className="panel-head"><h2>Test and sample draft</h2></div>
        <div className="panel-body">
          <p className="faint int-intro">
            Test sends one tiny request with the saved key and model. A sample draft is one draft on a made-up
            organisation and event, as a run&apos;s draft is written. Each counts in today&apos;s drafts and spend.
          </p>
          <div className="form-actions" style={{ marginTop: 0 }}>
            <button type="button" className="btn" onClick={test} aria-disabled={wait}>
              {busy === "test" ? "Testing..." : "Test"}
            </button>
            <label htmlFor={`${id}-sample-model`} className="faint">Model for the sample draft</label>
            <select id={`${id}-sample-model`} className="select" value={sampleModel}
                    onChange={(e) => setSampleModel(e.target.value)}>
              {status.models.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
            </select>
            <button type="button" className="btn" onClick={() => draft()} aria-disabled={wait}>
              {busy === "sample" ? "Drafting..." : "Sample draft"}
            </button>
          </div>
          <div role="alert" className={tested.failed || sampleErr ? "banner banner-error flush" : undefined}
               style={{ marginTop: 12 }}>
            {[tested.failed, sampleErr].filter(Boolean).join(" ")}
          </div>
          <div role="status" className={tested.ok ? "banner banner-ok flush" : undefined}>{tested.ok}</div>
          {sample && (
            <div className="countries-facts">
              <p>
                {isSimulated(sample) ? "Written by the simulated provider - nothing was sent to Claude."
                  : `Asked of ${nameOf(sample.model_asked)}`
                    + `${sample.model_served ? `; served by ${nameOf(sample.model_served)}` : ""}.`}
              </p>
              {!isSimulated(sample) && (
                <p>
                  Estimated cost {usd(sample.cost_micro_usd, 4)}, {took(sample.ms)}.
                  {sample.stop_reason && ` Stop reason: ${sample.stop_reason}.`}
                </p>
              )}
              {sample.usage.length > 0 && (
                <ul className="plain-list">
                  {sample.usage.map((u, i) => (
                    <li key={i}>{u.type} on {u.model}: {u.input_tokens} tokens in, {u.output_tokens} out</li>
                  ))}
                </ul>
              )}
              {sample.draft ? (
                <>
                  <DraftFrame senderName={sample.draft.sender_role} senderAddress="" subject={sample.draft.subject}
                              greeting={sample.draft.greeting} paragraphs={sample.draft.paragraphs}
                              buttonLabel={sample.draft.button_label} signOff={sample.draft.sign_off}
                              simulated={isSimulated(sample)} />
                  {sample.draft.red_flags.length > 0 && (
                    <p style={{ marginTop: 10 }}>Its red flags: {sample.draft.red_flags.join("; ")}.</p>
                  )}
                </>
              ) : <p className="banner banner-error flush">{notReady(sample)}</p>}
            </div>
          )}
          {offer && (
            <div className="form-actions">
              <button type="button" className="btn" onClick={() => draft("simulated")} aria-disabled={wait}>
                Show the simulated draft instead
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
