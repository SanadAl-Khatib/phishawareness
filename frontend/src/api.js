// Thin API client. The session itself lives in an httpOnly cookie set by
// the backend (backend/app/api/security.py) - this file never holds the
// access token, so an XSS payload can't read or exfiltrate it. Every
// request is sent with credentials so the browser attaches that cookie;
// state-changing requests also attach the CSRF cookie's value as a header
// (a value bound to this session - see backend/app/api/csrf.py). Only non-secret
// profile fields (role/tenant/email/department) are mirrored into
// localStorage, purely for UI state between page loads. URLs are relative:
// serve the built console on the API's own host (in dev Vite proxies /api).
// VITE_API_BASE only for the same host name on another port - the session
// cookies are SameSite=Lax and the CSRF cookie is host-only (review FX18).
import { saveFile } from "./download.js";
import { forgetViews } from "./peopleView.js";

const BASE = import.meta.env.VITE_API_BASE || "";

function readCookie(name) {
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return m ? decodeURIComponent(m[1]) : null;
}

// The profile kept for the next page load: what a sign-in stores (setSession -
// what signedIn() lets through, the backend's ProfileOut) and keepSessionDetails
// keeps fresh. Its shape: an object whose email and role are text, its
// organisation and department text or none, its 8-hour end a time or none (none
// in a profile kept before that end was). Anything else in that place is not
// this console's: it counts as NO profile and is removed - no page is drawn from
// it, at this load or the next (the user's Gate 2 answer E2: the card's "Reload
// to go on" holds - E2b, N900).
function profileShaped(p) {
  const none = (v) => v === undefined || v === null;
  const time = (v) => typeof v === "string" && !Number.isNaN(Date.parse(v));
  return typeof p?.email === "string" && typeof p.role === "string"
    && [p.tenant_id, p.department_scope].every((v) => none(v) || typeof v === "string")
    && (none(p.signed_in_until) || time(p.signed_in_until));
}
export function getSession() {
  try {
    let profile = null;
    try { profile = JSON.parse(localStorage.getItem("phish_session")); } catch { /* not JSON: no profile */ }
    if (profileShaped(profile)) return profile;
    localStorage.removeItem("phish_session");
  } catch { /* the browser's storage cannot be used here: no profile */ }
  return null;
}

// Moves on whenever the account at this browser changes (a sign-in stored,
// a sign-out or a 401 forgotten): work started for one account - a busy
// retry, a slow sign-out - never lands on the next one (review FX3).
let generation = 0;
// The question for the owner's code that paused requests wait on (Phase 7a,
// N19 - see paused()): it is over once the account at this browser changes -
// the requests that waited end with a 401 (the console has said why).
let pause = null;
// Block refused this account's last request on this network (Phase 7b, N192 -
// see outsideSaid()): what the console says until a request goes through.
let outside = false;
// The requests sent so far, counted, and the place of the latest one refused
// as outside (review FX50, RQ1, N467): only a request sent after that one says
// the network is let in again - one sent before it may have left before the
// network moved, however late its answer comes (see call()). And the mirror
// (review FX68): the place of the latest one that went through - a refusal of
// a request sent before it is old news, the network was let in by then.
let requestsSent = 0;
let refusedPlace = 0;
let passedPlace = 0;
function nextAccount() {
  shared = null;                // another account: no campaigns read of the last one's is shared (F9)
  kept = [];                    // ... and nothing of what the last one's marks stored is counted (R56-3)
  generation += 1;
  const over = pause;
  pause = null;
  over?.reject(new ApiError(401, SIGNED_OUT));
  outsideOver();                // the next account starts with nothing said
}

// The account THIS tab shows (review FX20): the stored one when the page
// loads - what App shows (re-review L4a: a page that asks nothing at first,
// such as the No-department card, is that account's too) - then whoever
// signs in here; null once it shows none (and a tab showing none takes the
// stored one at its first request). One session cookie serves the whole
// browser: after another tab signs in to ANOTHER account, this tab's requests
// would go as that account, so a page still showing the old one could change
// things in the new one's name. The stored profile is the browser's latest
// sign-in; a tab whose account it is not sends nothing more. (The same person
// signed in again elsewhere - a new session - is still this tab's account.)
let shown = getSession()?.email ?? null;
// A tab that has heard its account left - the browser signed out of it, or now answers for another, both found by
// a request (notThisTabs) or by App (another account's sign-in) - is nobody's until a sign-in in THIS tab
// (setSession): nothing it asks goes, and it never takes the stored account as its own - the reads that start in
// the same moment as the one that heard it (the Overview's four) included (Phase 8, O5, BD51-1).
const LEFT = Symbol("left");
const sameEmail = (a, b) => typeof a === "string" && typeof b === "string"
  && a.toLowerCase() === b.toLowerCase();

export function setSession(session) {
  // People's saved views (F3) are the account's that kept them: they go wherever this browser drops its account - a
  // sign-out, a session the server ended (an idle end, a sign-out in another tab: a 401) - and when another account
  // signs in here; the same account signing in again keeps them (F3b, the manager's finding)
  if (!session || !sameEmail(getSession()?.email, session.email)) forgetViews();
  nextAccount();
  // signed out here, or a real 401: nobody's until a sign-in here - the next session read takes no stored account
  // (FR1, RS3; only a page opened with nobody signed in takes it at its first request)
  shown = session ? session.email : LEFT;
  if (session) localStorage.setItem("phish_session", JSON.stringify(session));
  else localStorage.removeItem("phish_session");
}

// A page opened with nobody signed in - the test setup's state between two tests (a sign-out in a page leaves it
// nobody's, RS3, which is not where the next test's page starts). FOR THE TESTS' SETUP ONLY (the re-review's RX): a
// call from the console - a sign-out, a 401 - would quietly undo RS3, the page taking the next stored account again
// (leftTab.test.js pins that only test/setup.js calls it; the build drops it, nothing imports it).
export function pageOpenedSignedOut() {
  setSession(null);
  shown = null;
}

// Every request that goes with this tab's account names it (Phase 8, N1005 - the security review's RS1): the
// server refuses another account's session with 409 `other_account` before anything happens there (backend
// security.py), so a request on its way when another tab's sign-in or set-up takes the browser's one cookie
// changes nothing - also while that tab shows "Save your recovery codes", the cookie its account's and the stored
// profile still this tab's. The address percent-encoded as UTF-8: any address fits a header. A tab that shows no
// account yet names none (a request without the header is not refused).
const AS_HEADER = "X-Console-As";
export const OTHER_ACCOUNT_CODE = "other_account";
const asThisTab = () => (typeof shown === "string" ? { [AS_HEADER]: encodeURIComponent(shown) } : {});
// Last night's build marked a set-up's account here for the other tabs (FR1's client half of RS1); the server's
// rule replaced it (N1017) - a key left in a browser is removed when a page opens, and never read.
try { localStorage.removeItem("phish_signing_in"); } catch { /* storage unavailable: nothing was kept */ }

// This tab stops showing its account because the browser now answers for
// another one: work started for it lands nowhere, and the stored profile -
// the other tab's - stays.
export function forgetThisAccount() {
  nextAccount();
  shown = LEFT;
}

// "mine" - the request goes; "other" - the browser now answers for another
// account; "gone" - the browser has signed out of this tab's account (in
// another tab, or a sign-out the server did not confirm): its cookie may by
// now be someone else's, so nothing goes either (re-review L4b); "left" -
// this tab has heard one of those already (O5): nothing goes, nothing is said.
function thisTabsAccount() {
  if (shown === LEFT) return "left";
  const stored = getSession();
  if (shown === null) {
    shown = stored ? stored.email : null;
    return "mine";
  }
  if (stored === null) return "gone";
  return sameEmail(stored.email, shown) ? "mine" : "other";
}

// The SAME account's fresher details (a new department - no sign-out for it,
// review FX10): kept for the next page load, without moving `generation` on -
// work started for this account is still this account's.
export function keepSessionDetails(session) {
  // not over another account's sign-in that landed meanwhile (re-review L4c)
  if (sameEmail(getSession()?.email, session.email)) {
    localStorage.setItem("phish_session", JSON.stringify(session));
  }
}

// The CSRF value bound to this browser's session (backend security.py
// csrf_value): "__Host-pa_csrf" when the API runs in production (Secure
// cookies), "pa_csrf" otherwise. A sign-in that is not finished yet has its
// own (PENDING_CSRF - backend set_pending_cookies): its second step sends
// that one, never the value of a session another tab is using.
const SESSION_CSRF = "pa_csrf";
const PENDING_CSRF = "pa_pending_csrf";
const csrfCookie = (name) => readCookie(`__Host-${name}`) || readCookie(name);
const proofHeader = (value) => (value ? { "X-CSRF-Token": value } : {});
function csrfHeaders(method) {
  const m = (method || "GET").toUpperCase();
  if (m === "GET" || m === "HEAD") return {};
  return proofHeader(csrfCookie(SESSION_CSRF));
}

// Why the server ended a session (backend security.py SessionEnded): its
// code, its sentence and - signed in elsewhere - when, from which browser
// and which network that sign-in came. A 401 without a code this console
// knows (FastAPI's own "Not authenticated", a proxy page) reads as plainly
// signed out, with no sentence of the server's.
export const ENDED_CODES = ["signed_out", "idle", "expired", "signed_in_elsewhere",
                            "password_changed", "access_changed", "removed",
                            // Phase 7a (N18, N19)
                            "different_browser", "reported", "ended_by_owner", "network_code_failed"];
// a server's text, or null - one of only white space is no text (review FX117, as FX108's `detail`)
const textOrNull = (v) => (typeof v === "string" && v.trim() ? v : null);
function endedReason(body) {
  if (!body || !ENDED_CODES.includes(body.code)) return { code: "signed_out", detail: "", where: null };
  const w = body.where && typeof body.where === "object" ? body.where : null;
  return {
    code: body.code,
    detail: textOrNull(body.detail) || "",
    where: w && { at: textOrNull(w.at), browser: textOrNull(w.browser), network: textOrNull(w.network) },
  };
}

// The App listens for "phish-unauthorized"; `detail` is the endedReason (or
// the console's own other_account).
function announce(reason) {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("phish-unauthorized", { detail: reason }));
  }
}

function handleUnauthorized(reason) {
  setSession(null);
  announce(reason);
}

// A refused request. `message` is always one sentence to show as it is;
// `problems` lists what is wrong with a new password (the backend's
// PasswordProblems answer); `busy` marks the super admin's "try again" 503.
// A refusal that says what it is carries its `code` - for a code of two-step
// sign-in (the backend's StepRefusedOut): "wrong_code" with `triesLeft` at a
// sign-in, "locked" with `until` (ISO), "start_again", "no_secret".
// `secondName`: the lookup service's country in a refusal that names it (the
// setting's save, "own_network_outside_lookup" - N502), e.g. "France (FR)".
// `fields`: the fields a 422 names (FastAPI's `loc`), e.g. ["time_zone"].
// `recoveryUsed`: the sign-in Block stopped (`needs_approval`) was made with a
// recovery code, now used up - only the boolean true in the body says so (the
// user's Gate 2 answer C1, N645).
export class ApiError extends Error {
  constructor(status, message, { problems = [], retryAfter = null, code = null, triesLeft = null,
                                 until = null, secondName = null, fields = [], recoveryUsed = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.problems = problems;
    this.retryAfter = retryAfter;
    this.busy = status === 503 && retryAfter !== null;
    this.code = code;
    this.triesLeft = triesLeft;
    this.until = until;
    this.secondName = secondName;
    this.fields = fields;
    this.recoveryUsed = recoveryUsed;
  }
}

const UNREACHABLE = "The server cannot be reached - check the connection and try again.";
const OTHER_ACCOUNT = "This browser is now signed in to another account.";
const SIGNED_OUT = "You are signed out. Sign in to continue.";
const LONGEST_WAIT_S = 30;      // a longer Retry-After is shown, not waited for

// A refusal's JSON - null when it is not JSON (e.g. a proxy page).
async function bodyOf(res) {
  try { return await res.json(); } catch { return null; }
}

// Refusal bodies (backend schemas.py): {"detail": "<sentence>"} (ErrorOut);
// {"detail": {"password": [...]}} (PasswordProblems); FastAPI's own 422 is a
// list of {loc, msg} - it never echoes what was sent. A sentence of only
// white space is no words (review FX108): the not-proper sentence, as for "".
function toError(res, body) {
  const detail = body?.detail ?? null;
  const header = (res.headers.get("Retry-After") || "").trim();     // seconds; a date is ignored
  const retryAfter = /^\d+$/.test(header) ? Number(header) : null;
  const extra = { retryAfter, code: textOrNull(body?.code), until: textOrNull(body?.until),
                  triesLeft: Number.isInteger(body?.tries_left) ? body.tries_left : null,
                  secondName: textOrNull(body?.second_name), recoveryUsed: body?.recovery_used === true };
  if (typeof detail === "string" && detail.trim()) return new ApiError(res.status, detail, extra);
  if (detail && Array.isArray(detail.password)) {
    return new ApiError(res.status, "This password cannot be used.",
                        { ...extra, problems: detail.password.map(String) });
  }
  if (Array.isArray(detail) && detail.length) {
    const parts = detail.map((d) => {
      const field = Array.isArray(d?.loc) ? d.loc[d.loc.length - 1] : "";
      const what = String(d?.msg || "not valid").replace(/^Value error, /, "");
      const said = what.charAt(0).toLowerCase() + what.slice(1);
      return field ? `${field}: ${said}` : said;
    });
    return new ApiError(res.status, `${parts.join("; ")}.`,
      { ...extra, fields: detail.map((d) => (Array.isArray(d?.loc) ? String(d.loc[d.loc.length - 1]) : "")) });
  }
  return new ApiError(res.status,
    `The server did not answer properly (${res.status}) - try again in a moment.`, extra);
}

async function send(path, opts) {
  try {
    return await fetch(BASE + path, { ...opts, credentials: "include" });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
}

// One request under the console's rules - the answer if it succeeded; a 401
// signs the console out, saying why; any refusal throws an ApiError. The busy
// 503 comes from the visit note, written before the route runs (backend
// security.py), so asking again is safe for every method - once.
// `noSession`: a call whose proof is a token or a code, never the session
// cookie (setup, account links, "Forgot password?") - it goes whatever this
// browser's sign-in is now, and its 401 says nothing about a session (final
// review FL1: an emailed link failed after a sign-out in another tab).
// `mayPause` false: the request is never paused for the owner's code (the
// code's own request - it is the answer, and would wait for itself).
// `oneTimeCode`: the request carries a code of two-step sign-in (a step-up) -
// after a pause it is NOT sent again (N125): the code that answered the pause
// has used that code's time (each code works once, never an earlier one after
// a later - backend mfa.py), so it would be refused as wrong and counted on
// the account's lock. It fails with NOT_RESENT, for the next code.
// This tab's account is no longer the browser's ("other" / "gone" - see
// thisTabsAccount()): nothing goes - it would be another account's request
// (review FX20) - and the tab is signed out, saying why; the 401 to throw (a
// 401 like an ended session - the console has already said why).
function notThisTabs(account) {
  if (account === "left") return new ApiError(401, SIGNED_OUT);     // said already (O5)
  if (account === "other") {
    forgetThisAccount();
    announce({ code: "other_account", detail: "", where: null });
    return new ApiError(401, OTHER_ACCOUNT);
  }
  handleUnauthorized({ code: "signed_out", detail: "", where: null });
  shown = LEFT;                 // ... and nobody's until a sign-in here (O5): never the next stored account
  return new ApiError(401, SIGNED_OUT);
}
async function call(path, opts, { retried = false, noSession = false, mayPause = true, oneTimeCode = false } = {}) {
  const account = noSession ? "mine" : thisTabsAccount();
  if (account !== "mine") throw notThisTabs(account);
  // ... and names this tab's account (N1005); one without a session names none
  const sent = noSession ? opts : { ...opts, headers: { ...opts.headers, ...asThisTab() } };
  const asked = generation;
  const before = confirms;              // the confirms heard before this request went (FX16)
  const place = ++requestsSent;         // ... and its place among the requests sent (RQ1)
  const res = await send(path, sent);
  if (res.ok) {
    if (!noSession) wentThrough(place);
    return res;
  }
  const body = await bodyOf(res);
  // refused as another account's session (N1005): nothing happened there - this tab stops as when it finds that
  // itself before sending (notThisTabs); a late answer for an account that has left meanwhile does nothing (FX3).
  // Any other 409 is the change's own refusal.
  if (res.status === 409 && !noSession && body?.code === OTHER_ACCOUNT_CODE) {
    if (generation === asked) throw notThisTabs("other");
    throw toError(res, body);
  }
  // not an end either (Phase 7b, N192): Block refused this network - the session goes on, and the
  // next request from a trusted network simply works
  if (res.status === 401 && !noSession && body?.code === OUTSIDE_COUNTRY) {
    const sentence = textOrNull(body.detail) || OUTSIDE_SENTENCE;
    if (generation === asked && place > passedPlace) outsideSaid(sentence, place);      // FX68: not old news
    throw new ApiError(401, sentence, { code: OUTSIDE_COUNTRY });
  }
  // not an end: the request waits for the owner's code, then goes again (N19)
  if (res.status === 401 && !noSession && mayPause && body?.code === CONFIRM_AGAIN && generation === asked) {
    if (oneTimeCode && confirms !== before) {
      throw new ApiError(428, CODE_FIRST, { code: NOT_RESENT });     // its code's time is used: not sent
    }
    // sent before the last confirm: that confirm covers it - once more, nothing asked (FX16; sent
    // again, it counts from now: a second pause asks)
    if (confirms !== before) return call(path, opts, { retried, noSession });
    // a plain read may be the one asked again when the tab is shown (FX16 - see shownAgain())
    const probe = (opts.method || "GET").toUpperCase() === "GET" && !oneTimeCode ? { path, opts: sent } : null;
    await paused(textOrNull(body.detail) || CONFIRM_SENTENCE, probe);
    if (probe?.res) return probe.res;                 // its own answer, got when the tab was shown
    if (oneTimeCode) throw new ApiError(428, CODE_FIRST, { code: NOT_RESENT });     // never answered: not sent
    return call(path, opts, { retried, noSession });
  }
  // only the account that asked is signed out: a late 401 for one that has
  // left meanwhile must not end the next one's session here (review FX3)
  if (res.status === 401 && !noSession && generation === asked) handleUnauthorized(endedReason(body));
  const err = toError(res, body);
  if (err.busy && !retried && err.retryAfter <= LONGEST_WAIT_S) {
    await new Promise((resolve) => setTimeout(resolve, err.retryAfter * 1000));
    if (generation !== asked) throw err;      // another account now: never ask for it
    return call(path, opts, { retried: true, noSession, mayPause, oneTimeCode });
  }
  throw err;
}

// --- the code again on a network the sign-in has not used (Phase 7a, N19) ---
// The server pauses a request from such a network: a 401 `confirm_again`,
// which is NOT an end - the session goes on once the owner's code for that
// network has come. Every request paused meanwhile waits on ONE question: the
// App hears "phish-confirm-again" (`detail.sentence`: the server's) and asks
// for the code, confirmNetwork() sends it, and each paused request is asked
// again. A sign-out meanwhile (the 5th wrong code's end too) ends them all.
const CONFIRM_AGAIN = "confirm_again";
const CONFIRM_SENTENCE = "This sign-in is being used from a network it has not used before. Type the code from "
  + "your authenticator app to go on.";
// A network outside the countries the organisation trusts, under Block (Phase
// 7b, N192): the server refuses a request from it - a 401 `outside_country`,
// which is NOT an end either: nothing is signed out, the request fails with
// the server's sentence, and the next request from a trusted network simply
// works. The App hears "phish-outside-country" (`detail.sentence`) and says it
// until a request of this account sent after the refused one goes through
// ("phish-outside-over" - RQ1) - or the account leaves this tab; a refusal of a
// request sent before the latest one that went through says nothing (FX68).
// The code to go on is refused so too, before any code is looked at: its
// question stays.
export const OUTSIDE_COUNTRY = "outside_country";
const OUTSIDE_SENTENCE = "This network is outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told.";
function outsideSaid(sentence, place) {
  outside = true;
  refusedPlace = Math.max(refusedPlace, place);     // refusals may come back in another order
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("phish-outside-country", { detail: { sentence } }));
  }
}
// A session request of this account went through - its place is kept (FX68) - and
// so the network is let in again if it was sent after the latest one refused
// (RQ1, N467). Never by an account this tab has left: every request of the next
// one was sent after all of its own, so the next one's line has a later refusal
// than any of them (R7).
function wentThrough(place) {
  passedPlace = Math.max(passedPlace, place);       // answers may come back in another order
  if (place > refusedPlace) outsideOver();
}
function outsideOver() {
  if (!outside) return;
  outside = false;
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("phish-outside-over"));
}
// A step-up that was paused (`oneTimeCode`, N125): the page's own refusal - the
// form empties its field for the next code.
export const NOT_RESENT = "not_resent";
const CODE_FIRST = "This network needed your code first, so nothing was changed - type the next code your app "
  + "shows.";
// Each question has its own id (FX16): the App keys its dialog by it, so a
// question right after the last one never opens busy or with the old code.
// `probe`: a paused plain read ({path, opts}); the latest one is what is asked
// again when the tab is shown (shownAgain()).
let questions = 0;
// How many confirms this page has heard (its own right code, or a pause
// another tab answered): a request sent before the latest one that comes back
// paused is covered by it (FX16).
let confirms = 0;
function paused(sentence, probe = null) {
  if (!pause) {
    let resolve;
    let reject;
    const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
    questions += 1;
    pause = { promise, resolve, reject, id: questions, sentence, probe: null, probing: false, typed: "" };
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("phish-confirm-again", { detail: { sentence, id: questions } }));
    }
  }
  if (probe) pause.probe = probe;               // the latest paused read
  return pause.promise;
}
// The question waiting now ({id, sentence}), or null: the App asks it whenever
// the console shows - one first heard while it did not (a sign-out the server
// answered busy) is not lost (FX16).
export function pendingQuestion() {
  return pause ? { id: pause.id, sentence: pause.sentence } : null;
}
// What was typed for the question waiting now (the seventh browser look; chat 58): kept ON the question - in this
// page's memory only, never in the browser's storage, never in the address - so it lives exactly as long as the
// question: given back only for its own id (its dialog drawn again: an account link's page took the tab, then its
// Cancel - App), gone with it (answered here or in another tab, another account, an end: `pause` is let go) and at a
// sign-out (logout()). A next question starts with nothing.
export function typedFor(id) {
  return pause && pause.id === id ? pause.typed : "";
}
export function keepTyped(id, code) {
  if (pause && pause.id === id) pause.typed = code;
}
function pauseOver(over) {
  confirms += 1;
  pause = null;
  over.resolve();
}
// A second tab of the same account (FX16): the code typed there ends the pause
// for the session, not here. When this tab is shown again while its question
// waits, ONE paused plain read is asked again: a 200 - the pause is over here
// too (its answer is that request's own; the others go again, the App closes
// the dialog); paused still - the question stays; an end signs out as always.
async function shownAgain() {
  const p = pause;
  if (!p || !p.probe || p.probing || document.visibilityState !== "visible") return;
  // under the same check as every request (RF1): a tab whose account it no
  // longer is sends nothing - the probe would go with the other account's
  // cookie and hand its answer to this tab's paused read; the tab signs out
  const account = thisTabsAccount();
  if (account !== "mine") {
    notThisTabs(account);
    return;
  }
  p.probing = true;
  // taken once, before it goes (FX38): a read paused meanwhile becomes the
  // latest probe - it must not be handed this one's answer
  const probe = p.probe;
  const asked = generation;
  const place = ++requestsSent;         // a request sent too (RQ1)
  let res;
  try {
    res = await send(probe.path, probe.opts);
  } catch {
    res = null;                         // no answer: the question stays
  }
  p.probing = false;
  if (!res || pause !== p || generation !== asked) return;
  if (res.ok) {
    probe.res = res;
    wentThrough(place);                 // a request that went through, as any other (FX68)
    pauseOver(p);
    window.dispatchEvent(new CustomEvent("phish-confirm-over", { detail: { id: p.id } }));
    return;
  }
  const body = await bodyOf(res);
  if (res.status === 409 && body?.code === OTHER_ACCOUNT_CODE) {   // another account's session (N1005): this tab stops
    if (generation === asked) notThisTabs("other");
    return;
  }
  if (res.status === 401 && body?.code === OUTSIDE_COUNTRY) {      // no end: the question stays (N192)
    if (generation === asked && place > passedPlace) outsideSaid(textOrNull(body.detail) || OUTSIDE_SENTENCE, place);
    return;
  }
  if (res.status === 401 && body?.code !== CONFIRM_AGAIN && generation === asked) {
    handleUnauthorized(endedReason(body));
  }
}
if (typeof document !== "undefined") document.addEventListener("visibilitychange", shownAgain);

// A success answer's JSON - one that is not JSON (e.g. a web server's own
// page in place of the API) reads as a sentence, not a parser error.
const notProper = (status) => new ApiError(status,
  `The server did not answer properly (${status}) - try again in a moment.`);
// `unreadable`: what a request's own answer that cannot be read says - a change's is not a read's (C-4, `change` below)
async function readJson(res, unreadable = notProper) {
  if (res.status === 204) return null;
  try {
    return await res.json();
  } catch {
    throw unreadable(res.status);
  }
}

// What proves the request is this page's own: the session's CSRF value, read
// from its cookie - or `proof`, the value of the unfinished sign-in this page
// is in (second-step calls; null: it is in none, and nothing is sent).
async function req(path, { noSession = false, mayPause = true, oneTimeCode = false, proof, unreadable,
                            ...opts } = {}) {
  return readJson(await call(path, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...(proof === undefined ? csrfHeaders(opts.method) : proofHeader(proof)),
      ...(opts.headers || {}),
    },
  }, { noSession, mayPause, oneTimeCode }), unreadable);
}

// --- auth: a sign-in has two steps (Phase 6b) ---
// The password signs nobody in. Its answer says what this sign-in still
// needs - `next`: "code" (the authenticator's code) or "set_up" (an account
// without an authenticator sets two-step sign-in up) - for which account
// (`email`) and until when it can be finished (`expires_at`); two cookies set
// on it (httpOnly + its own CSRF value) carry the unfinished sign-in to the
// second step. An answer that is not that is never taken for a sign-in.
// a non-empty text - what a screen shows must be there (review FX10)
const filled = (value) => typeof value === "string" && value !== "";

function signInStep(body, status = 200) {
  if (!body || !["code", "set_up"].includes(body.next) || !filled(body.email)) throw notProper(status);
  return body;                  // { next, expires_at, email }
}

// One pending cookie pair per browser - but a page is in the middle of at most
// ONE sign-in: the one whose password step it made (login) or took up after a
// reload (signInState). Its CSRF value is kept here and goes with every
// second-step call - not whatever the cookie holds when the call is made:
// another tab may have begun another sign-in since, and a code typed here
// would be checked and counted for THAT account. With the kept value the
// server refuses such a call (403 `not_this_sign_in`) and nothing is checked,
// counted or ended (review FX14).
let signInProof = null;
function began(step, proof = csrfCookie(PENDING_CSRF)) {
  signInProof = proof;
  return step;
}

export async function login(email, password) {
  signInProof = null;
  const body = new URLSearchParams({ username: email, password });
  const res = await send("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body,
  });
  // One sentence for every account that cannot sign in (the backend gives
  // unknown / invited / disabled / wrong password the same 401).
  if (res.status === 401) throw new ApiError(401, "Incorrect email or password.");
  if (!res.ok) throw toError(res, await bodyOf(res));
  return began(signInStep(await readJson(res), res.status));
}

// The second step's calls: their proof is the unfinished sign-in's own
// cookies, never a session's - they go whatever this browser is signed in to,
// and a refusal (the backend's StepRefusedOut: ApiError `code`) says nothing
// about a session.
const second = (opts = {}) => ({ ...opts, noSession: true, proof: signInProof });
// Is this browser in the middle of a sign-in? (Its CSRF cookie is readable
// and lives exactly as long as the sign-in may.)
export const hasUnfinishedSignIn = () => csrfCookie(PENDING_CSRF) !== null;
// What that sign-in still needs - asked after a reload; it is not a try.
export async function signInState() {
  signInProof = null;
  // the proof is the cookie this question carries, read BEFORE asking: another
  // tab's password step may replace it while the answer is on its way, and the
  // answer is about the sign-in asked for - with the newer proof a code typed
  // here would be counted on the other account (re-review RR3)
  const asked = csrfCookie(PENDING_CSRF);
  return began(signInStep(await req("/api/v1/auth/login/state", { noSession: true })), asked);
}

// Signed in: the profile to keep (backend ProfileOut - no token in it; the
// httpOnly cookie set on the answer is what authenticates from here on) and,
// apart from it, what is only to be said once.
function signedIn(body, more) {
  if (!body || typeof body.email !== "string" || typeof body.role !== "string") throw notProper(200);
  const profile = { ...body };
  delete profile[more];
  return profile;               // { role, tenant_id, email, department_scope, signed_in_until }
}
// The authenticator's code - or one of the account's recovery codes (then
// `recoveryCodesLeft` says how many remain).
export async function sendCode(code) {
  const body = await req("/api/v1/auth/login/code", second(post({ code })));
  return { profile: signedIn(body, "recovery_codes_left"), recoveryCodesLeft: body.recovery_codes_left ?? null };
}
// Setting two-step sign-in up: the key for the authenticator app - `secret`
// to type (in groups of four), `qr` as rows of modules to draw ("1" dark).
function twoStepKey(key) {
  const rows = key?.qr;
  if (!filled(key?.secret) || !Array.isArray(rows) || !rows.length || !rows.every((r) => typeof r === "string")) {
    throw notProper(200);
  }
  return key;                   // { secret, uri, qr }
}
export const startTwoStep = async () => twoStepKey(await req("/api/v1/auth/totp/start", second({ method: "POST" })));
// ... confirmed with a code the app made from it: signed in, and the recovery
// codes - shown this once.
function newCodes(body) {
  const codes = body?.recovery_codes;
  if (!Array.isArray(codes) || !codes.length || !codes.every(filled)) throw notProper(200);
  return body.recovery_codes;
}
export async function confirmTwoStep(code) {
  const body = await req("/api/v1/auth/totp/confirm", second(post({ code })));
  return { recoveryCodes: newCodes(body), profile: signedIn(body, "recovery_codes") };
}

// --- the signed-in person's own two-step sign-in (the Account view). Each
// change is behind a code: a refusal is a 403 / 429 with its `code` (ApiError
// "wrong_code", "locked", "no_secret") - never an ended session.
export async function getTwoStep() {
  const body = await req("/api/v1/auth/two-step");
  if (!Number.isInteger(body?.recovery_codes_left)) throw notProper(200);
  return body.recovery_codes_left;
}
// A step-up's request: its body carries a code - never sent again after a
// pause (N125; the new app's code too: by then it may be past its time).
// `body`: what the change is, where it is more than its address.
const withCode = (code, body = {}) => ({ ...post({ ...body, code }), oneTimeCode: true });
// Ten new recovery codes (the earlier ones stop working) - `code`: the authenticator's. An answer that cannot be read -
// no JSON, or no codes in it - is a change made all the same (C-4's way, N1565): the server replaced the codes before
// it answered, so it is said as made - never "try again" as for a read (UNREAD_CHANGE).
const RENEWED_UNREAD = "New recovery codes were made, but the server's answer could not be read, so they cannot be "
  + "shown - the codes you had no longer work. Make new recovery codes again to get codes you can save.";
const codesShaped = (b) => Array.isArray(b?.recovery_codes) && b.recovery_codes.length > 0
  && b.recovery_codes.every(filled);
export const renewRecoveryCodes = async (code) =>
  newCodes(await change("/api/v1/auth/two-step/recovery-codes", withCode(code), codesShaped, RENEWED_UNREAD));
// Another authenticator app: its key, once `code` (the current app's, or a
// recovery code) shows who asks ...
export const replaceStart = async (code) =>
  twoStepKey(await req("/api/v1/auth/two-step/replace/start", withCode(code)));
// ... and a code the NEW app made finishes it: new recovery codes.
export const replaceConfirm = async (code) =>
  newCodes(await req("/api/v1/auth/two-step/replace/confirm", withCode(code)));
// ... or it is given up: the new app's key stops waiting at once - else it
// waits for this session until its `until` (review FX15). Never throws: a key
// the server did not hear about goes by itself then.
export async function replaceCancel() {
  try {
    await req("/api/v1/auth/two-step/replace/cancel", { method: "POST" });
  } catch {
    /* not heard: the key goes by itself at its `until` */
  }
}

// --- the signed-in person's own Security page (Phase 7a, N17; backend
// routes_security.py): what signed in to the account in the last 90 days, from
// where, and what the sign-in watch noticed - six lists, newest first. Nothing
// here asks for a code of its own (N11): it only takes access away. On a
// network the sign-in has not used it is paused like every request (Gate 2 A2).
const SECURITY_LISTS = ["sessions", "unfinished", "devices", "sign_ins", "events", "wrong_passwords"];
// Each row of the six lists is an object, and each event's country of the shape the lists draw (`outsideShaped`,
// below): anything else would throw while the page is drawn - no proper answer, never a blank console (review
// FX106, N725).
export async function getSecurity() {
  const body = await req("/api/v1/security");
  if (!body || !SECURITY_LISTS.every((list) => Array.isArray(body[list]) && body[list].every(anObject))
      || !body.events.every((row) => outsideShaped(row.country))) throw notProper(200);
  return body;
}
// Another sign-in of the account ends - a running one or one waiting for its
// code (a 404 when it has ended meanwhile; this sign-in ends by signing out).
export const endSignIn = (id) => req(`/api/v1/security/sessions/${id}/end`, { method: "POST" });
// A device is forgotten: its next sign-in counts as a new device again.
export const forgetDevice = (id) => req(`/api/v1/security/devices/${id}/forget`, { method: "POST" });
// "This wasn't me" (N9, Gate 1 Q3): every sign-in of the account ends - this
// one too (the answer clears this browser's session cookies) - the password
// stops working until a new one is chosen with the emailed link, the unused
// recovery codes are cancelled and every device is forgotten. The console then
// signs itself out, saying so in its own words: the person pressed it here. Not
// for an account that has left this tab meanwhile (review FX3).
export const REPORTED_HERE = "You said a sign-in wasn't you, so every sign-in to your account has ended - this one "
  + "too. Check your email for the link to choose a new password; it works for 1 hour. Then sign in with your new "
  + "password and your authenticator app.";
// ... when the server could not send the link (review SF2, FX27; its answer's
// `link`: "not_sent", N128): the report stands all the same - "Forgot
// password?" sends another link to an account set aside (N42). The signed-out
// screen offers it (`forgot`). The portal's page says the same.
export const REPORTED_NOT_SENT = "You said a sign-in wasn't you, so every sign-in to your account has ended - this "
  + "one too. The link to choose a new password could not be sent just now - use \"Forgot password?\" in a few "
  + "minutes. Then sign in with your new password and your authenticator app.";
export async function wasntMe() {
  const asked = generation;
  const body = await req("/api/v1/security/wasnt-me", { method: "POST" });
  if (body?.status !== "reported") throw notProper(200);
  const notSent = body.link === "not_sent";       // "sent", or an older server's answer without it: as before
  if (generation === asked) {
    handleUnauthorized({ code: "reported", detail: notSent ? REPORTED_NOT_SENT : REPORTED_HERE, where: null,
                         forgot: notSent });
  }
}

// --- the administrators' "To review" list (Phase 7a, N20; backend
// routes_review.py) - organisation administrators and the super administrator
// (anyone else: a 403). `state`: "open" (what waits) or "reviewed".
// Each entry is an object, and its active allowances are none (null, or not there) or a list - each with its
// `until` a time (the list names its last day by it) and its `countries` none or a list (review FX90 - the
// re-review's RF2-1, FX47's rule): anything else would throw while the list is drawn, and the console would go
// blank - it is no proper answer, a failed read. Its account is text - it is drawn as it is (review FX106, N725).
// (`aTime`, `anObject`: the setting's checks, below.)
const noneOr = (v, shaped) => v === undefined || v === null || shaped(v);
const allowancesShaped = (list) => noneOr(list, (l) => Array.isArray(l)
  && l.every((a) => aTime(a?.until) && noneOr(a.countries, Array.isArray)));
// An event's country as the lists draw it (review FX106, N725): its `outside` none (null, or not there) or a list
// of countries, each an object whose code is text - the lists map it, measure it and read each member, and "Allow
// until" draws each code in its picker. (No country, or no `files` / `lookup`: drawn as nothing - they never throw.)
const outsideShaped = (country) => noneOr(country?.outside, (list) => Array.isArray(list)
  && list.every((p) => anObject(p) && typeof p.code === "string"));
export async function getReview(state = "open") {
  const body = await req(`/api/v1/review?state=${state}`);
  // each entry's organisation's time zone (N507, FX66): a name, or none (null - UTC's days); not there: none
  const zoned = (e) => e?.time_zone === undefined || e.time_zone === null || typeof e.time_zone === "string";
  const shaped = (e) => anObject(e) && typeof e.account === "string" && zoned(e) && outsideShaped(e.country)
    && allowancesShaped(e.allowances);
  if (!Array.isArray(body?.entries) || !body.entries.every(shaped)) throw notProper(200);
  return body.entries;
}
// An entry is reviewed, with what the administrator found if they wrote it
// (no note: none is sent). A 404 when it is not on the list any more.
export const markReviewed = (id, note) => req(`/api/v1/review/${id}/reviewed`, post(note ? { note } : {}));
// "Allow until" (Phase 7b, N191, N212, N213) - on a sign-in Block stopped: the
// person may sign in from outside the trusted countries until the end of
// `until` (YYYY-MM-DD, of the organisation's days - the server checks today to
// 30 days on). `scope`: "these" (the countries that were outside then),
// "chosen" (`countries`, 1 to 30 codes) or "any" - with `code`, YOUR
// authenticator's (a step-up: never sent again after a pause, N125). The entry
// is marked reviewed with the note. Refused: 403 (your own entry, or
// "wrong_code"), 429 "locked", 422 (the date), 404 (not there any more). A yes
// that cannot be read (another shape, or no JSON): the allowance may have been
// given - ALLOW_UNREAD says so, as SAVE_UNREAD does (review FX85, N621).
const ALLOW_UNREAD = "The server's answer could not be read, so this page cannot tell whether the allowance was "
  + "given. Look at the Allowed list to see it.";
export async function allowUntil(id, { scope, countries, until, note, code }) {
  const body = { scope, until, ...(scope === "chosen" ? { countries } : {}), ...(note ? { note } : {}),
                 ...(scope === "any" ? { code } : {}) };
  let answer;
  try {
    answer = await req(`/api/v1/review/${id}/allow`, { ...post(body), oneTimeCode: scope === "any" });
  } catch (ex) {
    if (ex.status >= 200 && ex.status < 300) throw new ApiError(ex.status, ALLOW_UNREAD);    // no JSON
    throw ex;
  }
  if (answer?.status !== "allowed") throw new ApiError(200, ALLOW_UNREAD);
  return answer;
}
// An active allowance is removed (N191, N214): from the next sign-in or
// request it lets nothing through; its owner is told. 404: not active any more.
export const removeAllowance = (id) => req(`/api/v1/review/allowances/${id}/remove`, { method: "POST" });

// How long this browser's session lasts: the profile + signed_in_until,
// idle_until and now (the server's clock). Asking is NOT activity - it never
// keeps the session alive; keepAlive() does ("Still there?" - Stay signed in).
export const getSessionState = () => req("/api/v1/auth/session");
// Whose is the browser's session now - asked at the set-up's codes screen
// before the console opens, while this tab has stored nothing yet: another
// tab may have signed in meanwhile, any account, before or after this
// set-up, and only the server knows whose cookie the browser holds (review
// FX8, re-review RR2, final review F1). "mine" | "other" | "none" (no session
// any more). No usable answer counts as "mine": the console's session watch
// asks again as soon as it opens. A plain question - nothing is signed out -
// that names no account (N1005): whose the session is, is what it asks.
export async function whoseSessionNow(email) {
  try {
    const now = await req("/api/v1/auth/session", { noSession: true });
    return sameEmail(now?.email, email) ? "mine" : "other";
  } catch (e) {
    // a pause for this network's code is no end (FX18): the console asks for it once it opens -
    // nor is a network Block refuses (Phase 7b): the console says so once it opens
    return e?.status === 401 && e.code !== CONFIRM_AGAIN && e.code !== OUTSIDE_COUNTRY ? "none" : "mine";
  }
}
export const keepAlive = () => req("/api/v1/auth/session/keepalive", { method: "POST" });
// The owner's code for the network the paused requests came from (N19 - see
// paused()): right - they are all asked again; refused - an ApiError with the
// server's `code` ("wrong_code", "locked" with `until`, "set_up_first"), and
// they go on waiting; a 401 has signed the console out, saying why - and ended
// them. Only the authenticator's code: a recovery code is for signing in.
export async function confirmNetwork(code) {
  await req("/api/v1/auth/session/confirm", { ...post({ code }), mayPause: false });
  if (pause) pauseOver(pause);
}

// Never throws, and gives up after LOGOUT_WAIT_MS. Callers wait for it before
// offering sign-in (its answer clears the cookies - it must not land after the
// next sign-in), and it forgets only the account it signed out. What happened
// (review FX20):
//   "signed_out"    - the server ended the session (or it had ended already);
//   "busy"          - the server could not end it yet (503 + Retry-After): the
//                     session and this tab's account STAY - try again;
//   "unconfirmed"   - no answer in time, or another refusal: forgotten here,
//                     the session ends by itself after IDLE without use;
//   "other_account" - this browser now answers for another account: nothing
//                     was sent (it would have signed THAT one out) - or the
//                     server refused it as that account's (N1005), changing
//                     nothing; this tab stops showing its account either way.
// The server waits up to 5 s for the database before it answers busy
// (backend two_step.SIGN_IN_WAIT_MS): wait clearly longer, or "busy" could
// never be heard (re-review M1).
const LOGOUT_WAIT_MS = 8000;
export async function logout() {
  if (pause) pause.typed = "";     // a sign-out forgets what was typed for the question - also one answered busy
  const account = thisTabsAccount();
  // a tab that has left (O5) with another account stored now is the other case: its cookie is that account's
  if (account === "other" || (account === "left" && getSession() !== null)) {
    forgetThisAccount();
    return "other_account";
  }
  const leaving = generation;
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), LOGOUT_WAIT_MS);
  let outcome = "unconfirmed";
  try {
    const res = await fetch(BASE + "/api/v1/auth/logout", {
      method: "POST",
      credentials: "include",
      headers: { ...csrfHeaders("POST"), ...asThisTab() },
      signal: stop.signal,
    });
    if (res.ok || res.status === 401) outcome = "signed_out";
    else if (res.status === 409 && (await bodyOf(res))?.code === OTHER_ACCOUNT_CODE) outcome = "other_account";
    else if (toError(res, null).busy) outcome = "busy";
  } catch {
    /* no connection, or no answer in time */
  } finally {
    clearTimeout(timer);
  }
  if (generation !== leaving) return "signed_out";   // the account had left meanwhile (a 401)
  if (outcome === "other_account") {
    forgetThisAccount();                               // as above: that account's session and profile stay
    return outcome;
  }
  if (outcome !== "busy") setSession(null);
  return outcome;
}

// A set-up's yes for a sign-in this page has left (Phase 8, the manager's N2408 - the security review's S59-1): the
// browser now holds that account's session, which nobody chose. It is signed out at once, quietly, AS THAT ACCOUNT - the
// request names the set-up's own address (N1005) and carries `proof`, the CSRF value that answer set - never through
// logout(): this tab shows no account, so logout() would take the stored profile (another tab's) as its own - and send
// nothing, or be refused - and its setSession(null) would drop that tab's profile. Nothing stored is touched. Never
// throws; gives up after LOGOUT_WAIT_MS. true: no session of it stands in this browser any more - signed out, ended
// already (401), or the browser is another account's now (409); false: refused, or no answer in time.
export async function signOutLeft(email, proof) {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), LOGOUT_WAIT_MS);
  try {
    const res = await fetch(BASE + "/api/v1/auth/logout", {
      method: "POST",
      credentials: "include",
      headers: { ...proofHeader(proof), [AS_HEADER]: encodeURIComponent(email) },
      signal: stop.signal,
    });
    if (res.ok || res.status === 401) return true;
    return res.status === 409 && (await bodyOf(res))?.code === OTHER_ACCOUNT_CODE;
  } catch {
    return false;                       // no connection, or no answer in time
  } finally {
    clearTimeout(timer);
  }
}
// The CSRF value of the browser's session now - one per session (the server's HMAC of its id): what tells a session
// apart without asking (a late yes's sign-out is tried again only while the browser's session is still that one)
export const sessionProof = () => csrfCookie(SESSION_CSRF);
// The session a set-up's yes set, on a page that has left it - a late yes (N2408: SetUpTwoStep), or the recovery codes a
// timely one showed at a sign-in, dropped at a return (N2418, the security review's S59b-1: Entrance) - signed out as
// that account (signOutLeft); `proof`: the CSRF value that answer set. `told(gone)` after each try - the screen's words
// are the caller's. Refused or unanswered, it is tried again at 10 s, 1 minute, 5 minutes, then just past the idle end
// (the portal's leftSignedIn), each only while the browser's session is still that one (another sign-in since: not this
// browser's any more - nothing is sent, told as gone). Within this page only: no try survives a load (N2502).
const LEFT_AGAIN_MS = [10_000, 60_000, 300_000, 31 * 60_000];
export function signOutLeftYes(email, proof, told) {
  let tries = 0;
  async function attempt() {
    const gone = !proof || sessionProof() !== proof || await signOutLeft(email, proof);
    told(gone);
    if (!gone && tries < LEFT_AGAIN_MS.length) setTimeout(attempt, LEFT_AGAIN_MS[tries++]);
  }
  attempt();
}

// Gives this browser's unfinished sign-in up ("Use another account"). Never
// throws, asks once and gives up after LOGOUT_WAIT_MS: a sign-in the server
// did not hear about ends by itself within minutes. Callers wait for it
// before offering the password form - its answer clears that sign-in's
// cookies, and must not land after the next sign-in has set its own.
export async function cancelSignIn() {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), LOGOUT_WAIT_MS);
  try {
    await fetch(BASE + "/api/v1/auth/login/cancel", {
      method: "POST",
      credentials: "include",
      headers: proofHeader(signInProof),
      signal: stop.signal,
    });
  } catch {
    /* no connection, or no answer in time: that sign-in ends by itself */
  } finally {
    clearTimeout(timer);
  }
}

// --- first-run setup + account links (no session: the code / token is the proof) ---
const post = (body) => ({ method: "POST", body: JSON.stringify(body) });
const free = (opts = {}) => ({ ...opts, noSession: true });
export const setupStatus = () => req("/api/v1/setup/status", free());
export const startSetup = (code, email) => req("/api/v1/setup", free(post({ code, email })));
export const inspectLink = (token) => req("/api/v1/account/link/inspect", free(post({ token })));
export const completeLink = (token, password) =>
  req("/api/v1/account/link/complete", free(post({ token, password })));
export const forgotPassword = (email) => req("/api/v1/account/forgot", free(post({ email })));

// --- organisations (super admin) ---
// Checked for what the picker and the Organisations view draw (Phase 8, O4b - O4's rule; organisationsShaped, with
// the management lists below): another shape is a failed read (backend schemas.py OrganisationOut).
export const listOrganisations = async () => asShaped(await req("/api/v1/organisations"), organisationsShaped);
// (`code`: the ADMINISTRATOR's own authenticator's - a step-up; so below, for an invitation, a service token, a secret)
export const createOrganisation = (name, admin_email, code) =>
  req("/api/v1/organisations", withCode(code, { name, admin_email }));
// "Load sample data": development servers only (anywhere else a plain 404)
export const seedSample = (n_employees = 60, n_campaigns = 8) =>
  req("/api/v1/seed/synthetic", post({ n_employees, n_campaigns }));

export const recompute = (tid) =>
  req(`/api/v1/tenants/${tid}/recompute`, { method: "POST" });

// --- dashboard reads ---
const d = (tid) => `/api/v1/tenants/${tid}/dashboard`;
// The overview's answers - and the trend, the Trends page's too - are checked for what those pages draw from (the
// user's Gate 2 answer K2, N907; as FX47, FX90, FX106 for the newer screens): an answer of another shape is a
// failed read (the page's own "Couldn't load ...: The server did not answer properly (200) - ..."), never a page
// that cannot be drawn. Every answer the backend gives passes (routes_dashboard.py: an organisation with no data
// yet has zeros and empty lists; a department viewer's names its department in `scope`).
const aNumber = (v) => typeof v === "number";
const aText = (v) => typeof v === "string";
const aRecord = (v) => anObject(v) && !Array.isArray(v);
const numbers = (o, keys) => keys.every((k) => aNumber(o[k]));
const BANDS = ["Low", "Moderate", "High", "Critical"];
// `scores_as_of` (Phase 8, N1007 / N1008): when the saved scores it counts were computed - a time, or none (null:
// none is counted; not there: an older server - not known); the Overview says it beside what it draws from them
const summaryShaped = (s) => aRecord(s)
  && numbers(s, ["scored", "campaigns", "mean_hrs", "max_hrs", "mean_susceptibility",
                 "employees_with_breached_submission"])
  && noneOr(s.band_distribution, (b) => aRecord(b) && BANDS.every((k) => noneOr(b[k], aNumber)))
  && noneOr(s.scope, (sc) => aRecord(sc) && noneOr(sc.department, aText))
  && noneOr(s.scores_as_of, aTime);
const departmentsShaped = (list) => Array.isArray(list) && list.every((x) => aRecord(x)
  && aText(x.department) && aText(x.band) && numbers(x, ["employees", "worst_hrs", "mean_hrs"]));
// ... and `seen` (Phase 8, N1404): how many of its submissions THIS account was shown in Campaign alerts - a whole
// number, 0 or more (N1570: as every figure the console reads; a read without it is another shape) - and `department`
// (N1511, the security re-review's S-1): the department whose people its figures count, text, or null for the whole
// organisation (the server's `served_department` for the caller) - so one for the whole read (N1700, N1701).
// Campaign alerts' mark sends it back (`markCampaignsSeen`).
const aCount = (v) => Number.isInteger(v) && v >= 0;
const aDepartment = (v) => v === null || aText(v);
const campaignsShaped = (list) => Array.isArray(list) && list.every((c) => aRecord(c)
  && ["campaign_id", "name", "vector"].every((k) => aText(c[k]))
  && numbers(c, ["tier", "targets", "mean_depth", "opened", "clicked", "submitted", "reported"]) && aCount(c.seen)
  && aDepartment(c.department) && c.department === list[0].department);
const trendShaped = (t) => aRecord(t) && Array.isArray(t.points)
  && t.points.every((p) => aRecord(p) && aText(p.date) && numbers(p, ["mean_hrs", "high_or_critical", "n"]));
const asShaped = (body, check) => {
  if (!check(body)) throw notProper(200);
  return body;
};
// A CHANGE whose answer cannot be read - no JSON, or not of its shape (another server version, a proxy's page) - was
// made all the same: the server made it before it answered. It is said as made, with what the person must do to see
// it - never "try again" as for a read (C-4, N1131: tried again, a rotation makes a second secret, and the first, never
// shown, has replaced the old one already). `said`: the change's own words; the view says them as made (UNREAD_CHANGE).
export const UNREAD_CHANGE = "unread_change";
async function change(path, opts, check, said) {
  const unread = (status = 200) => new ApiError(status, said, { code: UNREAD_CHANGE });
  const body = await req(path, { ...opts, unreadable: unread });
  if (!check(body)) throw unread();
  return body;
}
export const getSummary = async (tid) => asShaped(await req(`${d(tid)}/summary`), summaryShaped);
export const getDepartments = async (tid) => asShaped(await req(`${d(tid)}/departments`), departmentsShaped);
export const getCampaigns = async (tid) => asShaped(await req(`${d(tid)}/campaigns`), campaignsShaped);
// The campaigns read, shared by the Overview and Campaign alerts (F9 - the user: "from the campaigns read the Overview
// already makes. No extra request"): the Overview reads afresh (`fresh`) and leaves its answer here; the alerts take
// that answer for the same organisation and round (a Recompute is a new round), read only where none is - and take
// every read made anew after it (`alertsReads`: the Overview shown again - the fourth browser look's B4-1, N1704). A
// failed read is not kept; another account starts with none. Each read is numbered as it starts (`n`); `list`: its
// answer once it came.
let shared = null;
let started = 0;                       // the campaigns reads this tab has started
const takers = new Set();              // the alerts drawn: each is given every read of its organisation and round
export function sharedCampaigns(tid, round, { fresh = false } = {}) {
  const key = `${tid}|${round}`;
  if (fresh || shared?.key !== key) {
    const answer = getCampaigns(tid);
    const asked = { key, n: ++started, answer, list: null };
    shared = asked;
    answer.then((list) => {
      asked.list = list;
      if (shared !== asked) return;              // left behind by a read started since - or by another account
      kept = kept.filter((m) => m.at >= asked.n);                     // this read holds them, and every later one
      for (const give of [...takers]) give(asked);
    }, () => { if (shared === asked) shared = null; });
  }
  return shared.answer;
}
// What this tab's marks stored (N1514 with B4-1, N1724): a read that started before a mark's 200 came may not hold it -
// the server answers the two in its own order - so on such a read each campaign named counts as seen what the server
// stores for a mark (N1513: the smaller of its figure and the larger of its seen and the figure marked), by the read's
// own figures; a read started after the 200 holds it - the server's word: the newest read's coming drops what it
// holds, and a read given late (the alerts' first answer, N1725) gets only what it may not hold (R56-3: every kept
// mark was laid on it). Only on a read of the department the mark was made under (S56-3): since N1511 a 200 for
// another department's figures stored nothing. So the alerts, and alerts drawn again (the console shown again after an
// account link's page, say), never count again what was just marked, and read nothing. `at`: how many reads had
// started when its 200 came; `department`: the one the mark said (null: the whole organisation); `figures`: campaign
// id -> the figure marked (the server's own ids: one organisation's never another's).
let kept = [];
export const seenAfter = (c, figure) => Math.min(c.submitted, Math.max(c.seen, figure));
function withKept(asked) {
  const department = asked.list[0]?.department;
  const counted = kept.filter((m) => m.at >= asked.n && m.department === department);
  return !counted.length ? asked.list : asked.list.map((c) => counted.reduce((x, m) => (m.figures.has(x.campaign_id)
    ? { ...x, seen: seenAfter(x, m.figures.get(x.campaign_id)) } : x), c));
}
// Campaign alerts' reads: `take(list)` is given the shared answer for the organisation and round - read where none is -
// then every read made anew (B4-1), each once: never one older than the read given last, and a read a newer one has
// left behind only when it is the alerts' first answer and nothing was given yet (N1725 - they never wait on a newer
// read that may fail); `failed(e)` the first answer's failure, while nothing was given - a later read that fails
// leaves the alerts as they were (the Overview says it). Returns the stop.
export function alertsReads(tid, round, take, failed) {
  const key = `${tid}|${round}`;
  let last = 0;                                       // the number of the read given last
  const give = (asked) => {
    if (asked.key !== key || asked.n <= last) return;
    last = asked.n;
    take(withKept(asked));
  };
  takers.add(give);
  sharedCampaigns(tid, round);
  const first = shared;
  first.answer.then(() => give(first), (e) => { if (!last) failed(e); });
  return () => takers.delete(give);
}
// Campaign alerts' mark (Phase 8, N1404 = D, the user's answer of 30 Nov): what the alerts showed is seen, ON THE
// SERVER, for this account - [{campaign_id, submitted}], each with the figure shown (backend routes_dashboard.py
// `campaigns_seen`, for the campaigns the account is served: it stores the smaller of its own figure now and the
// larger of what it held and the figure sent - N1513). Its answer is the same whatever was stored, {"status":
// "seen"}: any other is no proof the mark was stored (a proxy's page) - a failure, as a refusal is: nothing is
// called seen (N1571; marking again costs nothing). `department`: the one the read said its figures count, sent
// back as it gave it (N1511): the server stores the mark only while the account is served that department still -
// a tab that read before its viewer was moved marks nothing.
// What a 200 stored is kept for this account's reads that may not hold it (B4-1, N1724) - never for another account
// signed in here meanwhile (its `seen` is its own).
export async function markCampaignsSeen(tid, campaigns, department) {
  const who = getSession()?.email;
  const body = await req(`${d(tid)}/campaigns/seen`, post({ campaigns, department }));
  if (body?.status !== "seen") throw notProper(200);
  if (sameEmail(shown, who)) {
    kept.push({ at: started, department, figures: new Map(campaigns.map((c) => [c.campaign_id, c.submitted])) });
  }
}
// People and a person's drill-down too (Phase 8, P1 - K2's rule): the list, the person and the person's trend are
// checked for what the page and the drawer draw from (routes_dashboard.py `employees`, `employee_detail`,
// `employee_trend`: a person with no score yet has zeros and "Low"; a campaign gone has "" for its name and vector).
const aBool = (v) => typeof v === "boolean";
const aBand = (v) => BANDS.includes(v);
const employeesShaped = (list) => Array.isArray(list) && list.every((r) => aRecord(r)
  && ["employee_id", "full_name", "department"].every((k) => aText(r[k]))
  && noneOr(r.job_title, aText) && noneOr(r.seniority_level, aText) && aBand(r.hrs_band)
  && numbers(r, ["hrs", "susceptibility_index", "org_risk", "campaigns_scored"]));
const personsCampaignShaped = (c) => aRecord(c) && aText(c.campaign_id) && aText(c.vector)
  && noneOr(c.campaign_name, aText) && noneOr(c.tier, aNumber) && noneOr(c.penetration_ratio, aNumber)
  && numbers(c, ["compromise_depth", "campaign_risk_severity"]) && aBool(c.reported) && aBool(c.breached)
  && Array.isArray(c.reasons) && c.reasons.every(aText);
const employeeShaped = (e) => aRecord(e) && ["full_name", "department"].every((k) => aText(e[k]))
  && noneOr(e.job_title, aText) && noneOr(e.summary, aText) && aBand(e.hrs_band)
  && numbers(e, ["hrs", "susceptibility_index", "org_risk"])
  && Array.isArray(e.campaigns) && e.campaigns.every(personsCampaignShaped);
const employeeTrendShaped = (t) => aRecord(t) && Array.isArray(t.points)
  && t.points.every((p) => aRecord(p) && aText(p.date) && aNumber(p.hrs));
export const getEmployees = async (tid, params = {}) => {
  const q = new URLSearchParams(params).toString();
  return asShaped(await req(`${d(tid)}/employees${q ? "?" + q : ""}`), employeesShaped);
};
export const getEmployee = async (tid, eid) => asShaped(await req(`${d(tid)}/employees/${eid}`), employeeShaped);
export const getOrgTrend = async (tid, weeks = 8) => asShaped(await req(`${d(tid)}/trend?weeks=${weeks}`), trendShaped);
export const getEmployeeTrend = async (tid, eid, weeks = 8) =>
  asShaped(await req(`${d(tid)}/employees/${eid}/trend?weeks=${weeks}`), employeeTrendShaped);

// --- management: campaigns ---
const mg = (tid) => `/api/v1/tenants/${tid}/manage`;
// The management lists (Phase 8, O4 - K2's rule): each answer is checked for what its list draws (backend
// schemas.py CampaignOut, EmployeeOut, UserOut, ServiceTokenOut; a field with a default may be left out); another
// shape is a failed read - the list's own error line and "Try again" - never a list that cannot be drawn.
const listOf = (shaped) => (list) => Array.isArray(list) && list.every((x) => aRecord(x) && shaped(x));
const manageCampaignsShaped = listOf((c) => ["id", "name", "attack_vector", "status"].every((k) => aText(c[k]))
  && aNumber(c.tier) && noneOr(c.targets, aNumber) && noneOr(c.events, aNumber) && noneOr(c.sent, aNumber)
  && noneOr(c.local_run, aBool) && noneOr(c.notice, aText) && noneOr(c.external_ref, aText));
const rosterShaped = listOf((e) => ["id", "full_name", "email", "department"].every((k) => aText(e[k]))
  && noneOr(e.job_title, aText) && noneOr(e.seniority_level, aText) && noneOr(e.active, aBool));
const usersShaped = listOf((u) => ["id", "email", "role"].every((k) => aText(u[k])) && noneOr(u.status, aText)
  && noneOr(u.department_scope, aText) && noneOr(u.confirmed, aBool) && noneOr(u.two_step, aBool));
const tokensShaped = listOf((t) => ["id", "name", "status"].every((k) => aText(t[k]))
  && Array.isArray(t.scopes) && t.scopes.every(aText) && noneOr(t.created_by, aText)
  && aTime(t.created_at) && aTime(t.expires_at) && noneOr(t.last_used_at, aTime) && noneOr(t.revoked_at, aTime));
const organisationsShaped = listOf((o) => aText(o.id) && aText(o.name)
  && numbers(o, ["users", "invited", "employees"]) && noneOr(o.created_at, aTime));
// O4b: what the Integration tab and the scoring model draw - each field of its type (noneOr where the server may
// leave it out or send null); every answer the backend gives passes
const texts = (o, keys) => keys.every((k) => noneOr(o[k], aText));
const bools = (o, keys) => keys.every((k) => noneOr(o[k], aBool));
export const listCampaigns = async (tid) => asShaped(await req(`${mg(tid)}/campaigns`), manageCampaignsShaped);
export const createCampaign = (tid, body) =>
  req(`${mg(tid)}/campaigns`, { method: "POST", body: JSON.stringify(body) });
export const updateCampaign = (tid, cid, body) =>
  req(`${mg(tid)}/campaigns/${cid}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteCampaign = (tid, cid) =>
  req(`${mg(tid)}/campaigns/${cid}`, { method: "DELETE" });

// --- management: roster ---
export const listRoster = async (tid) => asShaped(await req(`${mg(tid)}/employees`), rosterShaped);
export const createEmployee = (tid, body) =>
  req(`${mg(tid)}/employees`, { method: "POST", body: JSON.stringify(body) });
export const updateEmployee = (tid, eid, body) =>
  req(`${mg(tid)}/employees/${eid}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteEmployee = (tid, eid) =>
  req(`${mg(tid)}/employees/${eid}`, { method: "DELETE" });
export async function importRoster(tid, file) {
  const fd = new FormData();
  fd.append("file", file);
  return readJson(await call(`${mg(tid)}/employees/import`, {
    method: "POST",
    headers: csrfHeaders("POST"), // let the browser set the multipart boundary itself
    body: fd,
  }));
}

// --- management: users (invitations - nobody is ever given a password) ---
export const listUsers = async (tid) => asShaped(await req(`${mg(tid)}/users`), usersShaped);
export const inviteUser = (tid, body, code) => req(`${mg(tid)}/users`, withCode(code, body));
export const resendInvite = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}/resend-invite`, { method: "POST" });
export const sendResetLink = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}/reset-password`, { method: "POST" });
// `code`: the ADMINISTRATOR's own authenticator's, for a role that ranks higher (a step-up); any other change has none
export const updateUser = (tid, uid, body, code) =>
  req(`${mg(tid)}/users/${uid}`, { ...(code === undefined ? post(body) : withCode(code, body)), method: "PATCH" });
export const deleteUser = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}`, { method: "DELETE" });
// someone's lost two-step sign-in - `code`: the ADMINISTRATOR's own authenticator's (a step-up)
export const resetTwoStep = (tid, uid, code) =>
  req(`${mg(tid)}/users/${uid}/reset-two-step`, withCode(code));

// --- management: service tokens for the organisation's scripts (org admins;
// the token itself is in makeServiceToken's answer and nowhere else) ---
const st = (tid) => `${mg(tid)}/service-tokens`;
export const listServiceTokens = async (tid) => asShaped(await req(st(tid)), tokensShaped);
export const makeServiceToken = (tid, body, code) => req(st(tid), withCode(code, body));
export const revokeServiceToken = (tid, id) => req(`${st(tid)}/${id}`, { method: "DELETE" });

// --- CSV export (auth'd download via blob) ---
// `still`: are the account and the organisation it was asked for still on show? Asked once the file is here: with
// another on show it is not saved, for neither its name nor its content says whose people it lists (the final
// security review, screens-3)
export async function downloadEmployeesCsv(tid, still = () => true) {
  let res;
  try {
    res = await call(`${mg(tid)}/export/employees.csv`, {});
  } catch (e) {
    if (e.status === 401) return;          // signed out already - nothing to report
    throw e;
  }
  const file = await res.blob();
  if (still()) saveFile("risk_scores.csv", file);   // its address let go after a minute, never at once (F4)
}

// --- management: integration (webhook + beacon config, secret rotation) ---
// (O4b: backend IntegrationConfigOut; a rotation's SecretRotateResult - its value is shown once)
const integrationShaped = (c) => aRecord(c) && ["tenant_id", "webhook_url", "beacon_url"].every((k) => aText(c[k]))
  && aBool(c.webhook_secret_set) && aBool(c.ingest_token_set) && bools(c, ["portal_service_token_set"]);
export const getIntegration = async (tid) => asShaped(await req(`${mg(tid)}/integration`), integrationShaped);
// `first`: no value was there before - its row said "not set", its button Generate - so its words speak of no old
// value and of nothing rotated (I1, N1712); the row says "configured" by then, its button Rotate (Integration.jsx)
export const rotateSecret = async (tid, field, code, { first = false } = {}) => change(
  `${mg(tid)}/integration/rotate`, withCode(code, { field }), (r) => aRecord(r) && aText(r.value),
  first ? "A value was made, but the server's answer could not be read, so it cannot be shown. Rotate it to get one "
    + "you can copy."
    : "A new value was made, but the server's answer could not be read, so it cannot be shown - the old value no longer "
  + "works. Rotate again to get one you can copy.");
// live inbound-event health (proves GoPhish/beacon are actually delivering) - O4b: IntegrationStatusOut, SourceHealth
const sourceShaped = (s) => aRecord(s) && aText(s.source) && numbers(s, ["total_events", "events_24h"])
  && noneOr(s.last_event_at, aTime) && noneOr(s.event_types, (t) => aRecord(t) && Object.values(t).every(aNumber));
const integrationStatusShaped = (st) => aRecord(st) && Array.isArray(st.sources) && st.sources.every(sourceShaped)
  && numbers(st, ["linked_campaigns", "total_campaigns"]) && noneOr(st.other_events, aNumber);
export const getIntegrationStatus = async (tid) =>
  asShaped(await req(`${mg(tid)}/integration/status`), integrationStatusShaped);

// --- management: scoring settings (aggregation model) - O4b: ScoringSettingsOut, the save's answer too (it is
// drawn as the model in use) ---
const scoringShaped = (c) => aRecord(c) && ["aggregation", "aggregation_source", "default_aggregation"]
  .every((k) => aText(c[k])) && numbers(c, ["blend_alpha", "default_blend_alpha"]);
export const getSettings = async (tid) => asShaped(await req(`${mg(tid)}/settings`), scoringShaped);
export const updateSettings = async (tid, body) => change(`${mg(tid)}/settings`,
  { method: "PATCH", body: JSON.stringify(body) }, scoringShaped,
  "Saved, but the server's answer could not be read - reload the page to see the model in use.");

// --- management: the sign-in countries (Phase 7b, N185-N187, N209; administrators) ---
// The answer has the shape the page draws (review FX47 - FX29's rule): every field it reads, of its
// type - else it is not the setting (a proxy's page, an older or broken server) and is never drawn as
// one: a page that would go blank, or a setting that is not.
const textOrNone = (v) => v === null || typeof v === "string";
const parses = (v) => typeof v === "string" && !Number.isNaN(Date.parse(v));
// a day as the server writes one (YYYY-MM-DD) - a real one: Date rolls an impossible day on ("2026-02-31" is 3 March),
// so it must come back as itself
const aDay = (v) => typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) && parses(`${v}T00:00:00Z`)
  && new Date(`${v}T00:00:00Z`).toISOString().startsWith(v);
// a time as the server writes one (ISO 8601, the day first) - of a day that exists: another would be drawn as the day
// it rolls on to (Phase 9c, F-a, N3538)
const aTime = (v) => parses(v) && aDay(v.slice(0, 10));
const anObject = (v) => v !== null && typeof v === "object";
function settingShaped(b) {
  if (!anObject(b) || !anObject(b.your_address) || !anObject(b.data) || !anObject(b.lookup)) return false;
  const { your_address: a, data: d, lookup: lk } = b;
  return ["off", "alert", "block"].includes(b.mode)
    && Array.isArray(b.countries) && b.countries.every((c) => filled(c?.code) && filled(c?.name))
    && textOrNone(b.time_zone) && typeof b.second_source === "boolean"
    && (b.updated_at === null || aTime(b.updated_at)) && textOrNone(b.updated_by)
    && [a.country, a.name, a.second, a.second_name].every(textOrNone)
    && typeof d.has_data === "boolean" && typeof d.is_old === "boolean" && (!d.has_data || aDay(d.date))
    && typeof b.install_off === "boolean" && typeof b.install_switch_unknown === "boolean" && textOrNone(b.warning)
    && typeof b.portal_token === "boolean" && (b.portal_read_at === null || aTime(b.portal_read_at))
    && filled(lk.provider) && filled(lk.credit) && typeof lk.credit_url === "string" && typeof lk.service === "boolean"
    && (lk.last_answer === null || aTime(lk.last_answer))
    && Number.isInteger(lk.not_asked_yesterday) && lk.not_asked_yesterday >= 0;
}
// The setting as saved, the caller's address now, the country data's state and the lookup's, and the
// portal's reads of it - `portal_token` (the organisation has one) and `portal_read_at` (when its portal
// last read the setting; null: never noted - N501) (backend SignInCountriesOut). Of another shape: a
// failed read.
export async function getSignInCountries(tid) {
  const body = await req(`${mg(tid)}/sign-in-countries`);
  if (!settingShaped(body)) throw notProper(200);
  return body;
}
// The whole setting, and `code`: YOUR authenticator's (a step-up - never sent again after a pause,
// N125). Off takes no countries and no time zone. Refused with nothing saved and the code not used:
// 409 with its `code` (no_country_data, no_lookup_service, no_address, own_network_outside - by the
// registry files -, own_network_outside_lookup - by the lookup service, with its country: `secondName`,
// N502); a wrong code (403 wrong_code) or a lock (429 locked) count as at any step-up. Its answer
// says whether this save changed the setting - `changed` (N503, review FX49: only then were the other
// administrators told). An answer of another shape, or a yes with no JSON at all (a proxy's page - review FX92,
// as `allowUntil`): the save may have gone through - SAVE_UNREAD says so.
const SAVE_UNREAD = "The server's answer to the save could not be read, so this page cannot tell whether the "
  + "setting was saved. Load the page again to see it.";
export async function saveSignInCountries(tid, { mode, countries, time_zone, second_source, code }) {
  const on = mode !== "off";
  const body = { mode, countries: on ? countries : [], time_zone: on ? time_zone : null,
                 second_source: on && second_source, code };
  let answer;
  try {
    answer = await req(`${mg(tid)}/sign-in-countries`,
                       { method: "PUT", body: JSON.stringify(body), oneTimeCode: true });
  } catch (ex) {
    if (ex.status >= 200 && ex.status < 300) throw new ApiError(ex.status, SAVE_UNREAD);    // no JSON
    throw ex;
  }
  if (!settingShaped(answer) || typeof answer.changed !== "boolean") throw new ApiError(200, SAVE_UNREAD);
  return answer;
}

// --- management: GoPhish sync (single-console, read-only pull) ---
// (O4b: GoPhishStatusOut - the save's answer too, drawn as the connection - and GoPhishCampaignView)
const gophishShaped = (s) => aRecord(s) && aBool(s.configured) && aBool(s.reachable) && aText(s.base_url)
  && aNumber(s.campaign_count) && texts(s, ["error", "source"])
  && bools(s, ["api_key_set", "verify_tls", "verify_tls_override"]);
const gophishCampaignsShaped = listOf((c) => noneOr(c.id, aNumber) && texts(c, ["name", "status"])
  && bools(c, ["linked"]) && noneOr(c.stats, (st) => aRecord(st)
    && ["opened", "clicked", "submitted"].every((k) => noneOr(st[k], aNumber))));
export const getGoPhishStatus = async (tid) =>
  asShaped(await req(`${mg(tid)}/integration/gophish/status`), gophishShaped);
const CONNECTION_UNREAD = "Saved, but the server's answer could not be read - reload the page to see the connection.";
export const setGoPhishConfig = async (tid, body) => change(`${mg(tid)}/integration/gophish/config`,
  { method: "POST", body: JSON.stringify(body) }, gophishShaped, CONNECTION_UNREAD);
export const listGoPhishCampaigns = async (tid) =>
  asShaped(await req(`${mg(tid)}/integration/gophish/campaigns`), gophishCampaignsShaped);
// The sync's answer (GoPhishSyncResult) - what its line draws: the campaigns synced, the events ingested and those
// already known, each a whole number, 0 or more; and the recipients left out of their campaign and the campaigns not
// synced because GoPhish sent a text holding a NUL character, which no database is given (N1816, S11's `3e6fd37`), or
// did not give the campaign (N3966) - an older server leaves those two out. A sync is a change: an answer it cannot read is said as made (C-4, N1131).
const gophishSyncShaped = (r) => aRecord(r)
  && ["campaigns_synced", "events_ingested", "skipped_existing"].every((k) => aCount(r[k]))
  && ["recipients_not_synced", "campaigns_not_synced", "campaigns_redated", "campaigns_date_kept",
    "campaigns_unlinked", "recipients_removed"]
    .every((k) => noneOr(r[k], aCount));
export const syncGoPhish = (tid) => change(`${mg(tid)}/integration/gophish/sync`, { method: "POST" },
  gophishSyncShaped,
  "Synced, but the server's answer could not be read - sync again to see what was synced and what was not.");


// --- management: Entra (Azure AD) directory sync ---
// (O4b: the plain answers of manage/directory.py - a connection test merged with the saved settings - and a preview
// of the people the directory would bring in)
const directoryShaped = (s) => aRecord(s) && aBool(s.ok) && aBool(s.configured) && texts(s, ["error", "source"]);
const entraShaped = (s) => directoryShaped(s) && texts(s, ["entra_tenant_id"])
  && bools(s, ["client_id_set", "client_secret_set"]);
const previewShaped = (p) => aRecord(p) && listOf((u) => ["full_name", "email", "department", "job_title"]
  .every((k) => aText(u[k])) && texts(u, ["seniority_level"]))(p.users);
// A directory's save is a change too (F-c, TS-2). Nothing of its answer is drawn - the panel reads the status after it,
// held to its own shape - so whatever JSON it is will do
const anyAnswer = () => true;
export const setEntraConfig = (tid, body) => change(`${mg(tid)}/integration/entra/config`,
  { method: "POST", body: JSON.stringify(body) }, anyAnswer, CONNECTION_UNREAD);
export const getEntraStatus = async (tid) => asShaped(await req(`${mg(tid)}/integration/entra/status`), entraShaped);
export const previewEntra = async (tid) => asShaped(await req(`${mg(tid)}/integration/entra/preview`), previewShaped);
// The directory sync's answer (upsert_roster_from_directory, Entra's and on-prem AD's) - what its line draws: the people
// the directory sent and those new, updated and skipped, each a whole number, 0 or more; and `not_synced`, the records
// passed over because a text of theirs holds a NUL character (N1816 - S12's own count, the manager's N1827) - an older
// server leaves it out. An import is a change: an answer it cannot read is said as made (C-4, N1131).
const directorySyncShaped = (r) => aRecord(r)
  && ["total", "created", "updated", "skipped"].every((k) => aCount(r[k])) && noneOr(r.not_synced, aCount);
const IMPORT_UNREAD = "Imported, but the server's answer could not be read - import again to see what was imported "
  + "and what was not.";
export const syncEntra = (tid) => change(`${mg(tid)}/integration/entra/sync`, { method: "POST" },
  directorySyncShaped, IMPORT_UNREAD);

// --- management: GoPhish full campaign lifecycle (operator control) ---
// (O4b: what the campaign control lists - integrations/gophish_admin.py: GoPhish's id and name, a page's capture
// flags, a sending profile's address, a group's number of targets)
const named = (more = () => true) => listOf((x) => noneOr(x.id, aNumber) && texts(x, ["name"]) && more(x));
export const gpTemplates = async (tid) => asShaped(await req(`${mg(tid)}/integration/gophish/templates`), named());
export const gpPages = async (tid) => asShaped(await req(`${mg(tid)}/integration/gophish/pages`),
  named((p) => bools(p, ["capture_credentials", "capture_passwords"])));
export const gpSmtp = async (tid) => asShaped(await req(`${mg(tid)}/integration/gophish/smtp`),
  named((m) => texts(m, ["from_address"])));
export const gpGroups = async (tid) => asShaped(await req(`${mg(tid)}/integration/gophish/groups`),
  named((g) => noneOr(g.targets, aNumber)));
export const gpGroupFromRoster = (tid, body) =>
  req(`${mg(tid)}/integration/gophish/groups/from-roster`, { method: "POST", body: JSON.stringify(body) });
export const gpLaunch = (tid, body) =>
  req(`${mg(tid)}/integration/gophish/campaigns/launch`, { method: "POST", body: JSON.stringify(body) });
export const gpComplete = (tid, id) =>
  req(`${mg(tid)}/integration/gophish/campaigns/${id}/complete`, { method: "POST" });
export const gpDelete = (tid, id) =>
  req(`${mg(tid)}/integration/gophish/campaigns/${id}`, { method: "DELETE" });


// --- management: on-prem AD (LDAP) directory sync ---
export const setLdapConfig = (tid, body) => change(`${mg(tid)}/integration/ldap/config`,
  { method: "POST", body: JSON.stringify(body) }, anyAnswer, CONNECTION_UNREAD);
const ldapShaped = (s) => directoryShaped(s)
  && texts(s, ["ldap_uri", "ldap_base_dn", "ldap_bind_dn", "ldap_user_filter"]) && bools(s, ["bind_password_set"]);
export const getLdapStatus = async (tid) => asShaped(await req(`${mg(tid)}/integration/ldap/status`), ldapShaped);
export const previewLdap = async (tid) => asShaped(await req(`${mg(tid)}/integration/ldap/preview`), previewShaped);
export const syncLdap = (tid) => change(`${mg(tid)}/integration/ldap/sync`, { method: "POST" },
  directorySyncShaped, IMPORT_UNREAD);

// What the area modules of Phase 9c (aiApi.js, simApi.js, explainApi.js) build their calls from (S4 - TR-12): the one
// request function, a JSON POST, a save whose answer may not be read (UNREAD_CHANGE) and a coded save, an answer held
// to its shape - and the shape checks, so each new answer is checked as the console's own are.
export { req, post, change, asShaped, withCode, aText, aNumber, aRecord, aBool, aCount, aDay, aTime, noneOr, listOf,
  numbers, texts, bools, textOrNull };
