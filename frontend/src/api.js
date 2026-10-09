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

const BASE = import.meta.env.VITE_API_BASE || "";

// Development servers save account email in a dev outbox instead of sending
// it (backend `outbox: true`); its viewer lives on the backend itself (the
// Vite proxy deliberately does not forward it - it is for a local browser).
export const DEV_OUTBOX_URL = `${BASE || "http://localhost:8000"}/dev/outbox`;

function readCookie(name) {
  const m = document.cookie.match(new RegExp(`(?:^|; )${name}=([^;]*)`));
  return m ? decodeURIComponent(m[1]) : null;
}

export function getSession() {
  try {
    return JSON.parse(localStorage.getItem("phish_session") || "null");
  } catch {
    return null;
  }
}

// Moves on whenever the account at this browser changes (a sign-in stored,
// a sign-out or a 401 forgotten): work started for one account - a busy
// retry, a slow sign-out - never lands on the next one (review FX3).
let generation = 0;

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
const sameEmail = (a, b) => typeof a === "string" && typeof b === "string"
  && a.toLowerCase() === b.toLowerCase();

export function setSession(session) {
  generation += 1;
  shown = session ? session.email : null;
  if (session) localStorage.setItem("phish_session", JSON.stringify(session));
  else localStorage.removeItem("phish_session");
}

// This tab stops showing its account because the browser now answers for
// another one: work started for it lands nowhere, and the stored profile -
// the other tab's - stays.
export function forgetThisAccount() {
  generation += 1;
  shown = null;
}

// "mine" - the request goes; "other" - the browser now answers for another
// account; "gone" - the browser has signed out of this tab's account (in
// another tab, or a sign-out the server did not confirm): its cookie may by
// now be someone else's, so nothing goes either (re-review L4b).
function thisTabsAccount() {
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
// cookies), "pa_csrf" otherwise.
function csrfHeaders(method) {
  const m = (method || "GET").toUpperCase();
  if (m === "GET" || m === "HEAD") return {};
  const csrf = readCookie("__Host-pa_csrf") || readCookie("pa_csrf");
  return csrf ? { "X-CSRF-Token": csrf } : {};
}

// Why the server ended a session (backend security.py SessionEnded): its
// code, its sentence and - signed in elsewhere - when, from which browser
// and which network that sign-in came. A 401 without a code this console
// knows (FastAPI's own "Not authenticated", a proxy page) reads as plainly
// signed out, with no sentence of the server's.
export const ENDED_CODES = ["signed_out", "idle", "expired", "signed_in_elsewhere",
                            "password_changed", "access_changed", "removed"];
const textOrNull = (v) => (typeof v === "string" && v ? v : null);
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
export class ApiError extends Error {
  constructor(status, message, { problems = [], retryAfter = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.problems = problems;
    this.retryAfter = retryAfter;
    this.busy = status === 503 && retryAfter !== null;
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
// list of {loc, msg} - it never echoes what was sent.
function toError(res, body) {
  const detail = body?.detail ?? null;
  const header = (res.headers.get("Retry-After") || "").trim();     // seconds; a date is ignored
  const retryAfter = /^\d+$/.test(header) ? Number(header) : null;
  const extra = { retryAfter };
  if (typeof detail === "string" && detail) return new ApiError(res.status, detail, extra);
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
    return new ApiError(res.status, `${parts.join("; ")}.`, extra);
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
async function call(path, opts, { retried = false, noSession = false } = {}) {
  const account = noSession ? "mine" : thisTabsAccount();
  if (account === "other") {
    // nothing goes: it would be the other account's request (review FX20); a
    // 401 like an ended session - the console has already said why
    forgetThisAccount();
    announce({ code: "other_account", detail: "", where: null });
    throw new ApiError(401, OTHER_ACCOUNT);
  }
  if (account === "gone") {
    handleUnauthorized({ code: "signed_out", detail: "", where: null });
    throw new ApiError(401, SIGNED_OUT);
  }
  const asked = generation;
  const res = await send(path, opts);
  if (res.ok) return res;
  const body = await bodyOf(res);
  // only the account that asked is signed out: a late 401 for one that has
  // left meanwhile must not end the next one's session here (review FX3)
  if (res.status === 401 && !noSession && generation === asked) handleUnauthorized(endedReason(body));
  const err = toError(res, body);
  if (err.busy && !retried && err.retryAfter <= LONGEST_WAIT_S) {
    await new Promise((resolve) => setTimeout(resolve, err.retryAfter * 1000));
    if (generation !== asked) throw err;      // another account now: never ask for it
    return call(path, opts, { retried: true, noSession });
  }
  throw err;
}

// A success answer's JSON - one that is not JSON (e.g. a web server's own
// page in place of the API) reads as a sentence, not a parser error.
async function readJson(res) {
  if (res.status === 204) return null;
  try {
    return await res.json();
  } catch {
    throw new ApiError(res.status,
      `The server did not answer properly (${res.status}) - try again in a moment.`);
  }
}

async function req(path, { noSession = false, ...opts } = {}) {
  return readJson(await call(path, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...csrfHeaders(opts.method),
      ...(opts.headers || {}),
    },
  }, { noSession }));
}

// --- auth ---
export async function login(email, password) {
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
  // The httpOnly cookie set on this response is what authenticates the
  // requests that follow; the answer is only the profile (backend ProfileOut -
  // no token in it to keep).
  return readJson(res); // { role, tenant_id, email, department_scope, signed_in_until }
}

// How long this browser's session lasts: the profile + signed_in_until,
// idle_until and now (the server's clock). Asking is NOT activity - it never
// keeps the session alive; keepAlive() does ("Still there?" - Stay signed in).
export const getSessionState = () => req("/api/v1/auth/session");
export const keepAlive = () => req("/api/v1/auth/session/keepalive", { method: "POST" });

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
//                     was sent (it would have signed THAT one out).
// The server waits up to 5 s for the database before it answers busy
// (backend routes_auth SIGN_IN_WAIT_MS): wait clearly longer, or "busy" could
// never be heard (re-review M1).
const LOGOUT_WAIT_MS = 8000;
export async function logout() {
  if (thisTabsAccount() === "other") {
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
      headers: csrfHeaders("POST"),
      signal: stop.signal,
    });
    if (res.ok || res.status === 401) outcome = "signed_out";
    else if (toError(res, null).busy) outcome = "busy";
  } catch {
    /* no connection, or no answer in time */
  } finally {
    clearTimeout(timer);
  }
  if (generation !== leaving) return "signed_out";   // the account had left meanwhile (a 401)
  if (outcome !== "busy") setSession(null);
  return outcome;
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
export const listOrganisations = () => req("/api/v1/organisations");
export const createOrganisation = (name, admin_email) =>
  req("/api/v1/organisations", post({ name, admin_email }));
// "Load sample data": development servers only (anywhere else a plain 404)
export const seedSample = (n_employees = 60, n_campaigns = 8) =>
  req("/api/v1/seed/synthetic", post({ n_employees, n_campaigns }));

export const recompute = (tid) =>
  req(`/api/v1/tenants/${tid}/recompute`, { method: "POST" });

// --- dashboard reads ---
const d = (tid) => `/api/v1/tenants/${tid}/dashboard`;
export const getSummary = (tid) => req(`${d(tid)}/summary`);
export const getDepartments = (tid) => req(`${d(tid)}/departments`);
export const getCampaigns = (tid) => req(`${d(tid)}/campaigns`);
export const getEmployees = (tid, params = {}) => {
  const q = new URLSearchParams(params).toString();
  return req(`${d(tid)}/employees${q ? "?" + q : ""}`);
};
export const getEmployee = (tid, eid) => req(`${d(tid)}/employees/${eid}`);
export const getOrgTrend = (tid, weeks = 8) =>
  req(`${d(tid)}/trend?weeks=${weeks}`);
export const getEmployeeTrend = (tid, eid, weeks = 8) =>
  req(`${d(tid)}/employees/${eid}/trend?weeks=${weeks}`);

// --- management: campaigns ---
const mg = (tid) => `/api/v1/tenants/${tid}/manage`;
export const listCampaigns = (tid) => req(`${mg(tid)}/campaigns`);
export const createCampaign = (tid, body) =>
  req(`${mg(tid)}/campaigns`, { method: "POST", body: JSON.stringify(body) });
export const updateCampaign = (tid, cid, body) =>
  req(`${mg(tid)}/campaigns/${cid}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteCampaign = (tid, cid) =>
  req(`${mg(tid)}/campaigns/${cid}`, { method: "DELETE" });

// --- management: roster ---
export const listRoster = (tid) => req(`${mg(tid)}/employees`);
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
export const listUsers = (tid) => req(`${mg(tid)}/users`);
export const inviteUser = (tid, body) => req(`${mg(tid)}/users`, post(body));
export const resendInvite = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}/resend-invite`, { method: "POST" });
export const sendResetLink = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}/reset-password`, { method: "POST" });
export const updateUser = (tid, uid, body) =>
  req(`${mg(tid)}/users/${uid}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteUser = (tid, uid) =>
  req(`${mg(tid)}/users/${uid}`, { method: "DELETE" });

// --- management: service tokens for the organisation's scripts (org admins;
// the token itself is in makeServiceToken's answer and nowhere else) ---
const st = (tid) => `${mg(tid)}/service-tokens`;
export const listServiceTokens = (tid) => req(st(tid));
export const makeServiceToken = (tid, body) => req(st(tid), post(body));
export const revokeServiceToken = (tid, id) => req(`${st(tid)}/${id}`, { method: "DELETE" });

// --- CSV export (auth'd download via blob) ---
export async function downloadEmployeesCsv(tid) {
  let res;
  try {
    res = await call(`${mg(tid)}/export/employees.csv`, {});
  } catch (e) {
    if (e.status === 401) return;          // signed out already - nothing to report
    throw e;
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "risk_scores.csv";
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// --- management: integration (webhook + beacon config, secret rotation) ---
export const getIntegration = (tid) => req(`${mg(tid)}/integration`);
export const rotateSecret = (tid, field) =>
  req(`${mg(tid)}/integration/rotate`, { method: "POST", body: JSON.stringify({ field }) });
// live inbound-event health (proves GoPhish/beacon are actually delivering)
export const getIntegrationStatus = (tid) => req(`${mg(tid)}/integration/status`);

// --- management: scoring settings (aggregation model) ---
export const getSettings = (tid) => req(`${mg(tid)}/settings`);
export const updateSettings = (tid, body) =>
  req(`${mg(tid)}/settings`, { method: "PATCH", body: JSON.stringify(body) });

// --- management: GoPhish sync (single-console, read-only pull) ---
export const getGoPhishStatus = (tid) => req(`${mg(tid)}/integration/gophish/status`);
export const setGoPhishConfig = (tid, body) =>
  req(`${mg(tid)}/integration/gophish/config`, { method: "POST", body: JSON.stringify(body) });
export const listGoPhishCampaigns = (tid) => req(`${mg(tid)}/integration/gophish/campaigns`);
export const syncGoPhish = (tid) =>
  req(`${mg(tid)}/integration/gophish/sync`, { method: "POST" });


// --- management: Entra (Azure AD) directory sync ---
export const setEntraConfig = (tid, body) =>
  req(`${mg(tid)}/integration/entra/config`, { method: "POST", body: JSON.stringify(body) });
export const getEntraStatus = (tid) => req(`${mg(tid)}/integration/entra/status`);
export const previewEntra = (tid) => req(`${mg(tid)}/integration/entra/preview`);
export const syncEntra = (tid) =>
  req(`${mg(tid)}/integration/entra/sync`, { method: "POST" });

// --- management: GoPhish full campaign lifecycle (operator control) ---
export const gpTemplates = (tid) => req(`${mg(tid)}/integration/gophish/templates`);
export const gpPages = (tid) => req(`${mg(tid)}/integration/gophish/pages`);
export const gpSmtp = (tid) => req(`${mg(tid)}/integration/gophish/smtp`);
export const gpGroups = (tid) => req(`${mg(tid)}/integration/gophish/groups`);
export const gpGroupFromRoster = (tid, body) =>
  req(`${mg(tid)}/integration/gophish/groups/from-roster`, { method: "POST", body: JSON.stringify(body) });
export const gpLaunch = (tid, body) =>
  req(`${mg(tid)}/integration/gophish/campaigns/launch`, { method: "POST", body: JSON.stringify(body) });
export const gpComplete = (tid, id) =>
  req(`${mg(tid)}/integration/gophish/campaigns/${id}/complete`, { method: "POST" });
export const gpDelete = (tid, id) =>
  req(`${mg(tid)}/integration/gophish/campaigns/${id}`, { method: "DELETE" });


// --- management: on-prem AD (LDAP) directory sync ---
export const setLdapConfig = (tid, body) =>
  req(`${mg(tid)}/integration/ldap/config`, { method: "POST", body: JSON.stringify(body) });
export const getLdapStatus = (tid) => req(`${mg(tid)}/integration/ldap/status`);
export const previewLdap = (tid) => req(`${mg(tid)}/integration/ldap/preview`);
export const syncLdap = (tid) =>
  req(`${mg(tid)}/integration/ldap/sync`, { method: "POST" });
