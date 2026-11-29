// A fake backend for console tests. It replaces only window.fetch (the
// outermost I/O) and answers from a table, so the real api.js and components
// run unchanged. Keys are "METHOD /path" (the query string is ignored); a
// value is an answer {status, body, headers}, a list of answers used in turn
// (the last one repeats), or a function (request) -> answer (may be async).
import { screen, waitFor } from "@testing-library/react";
import { expect, vi } from "vitest";

let unexpected = [];

// setup.js fails the test when a request matched no route.
export function takeUnexpected() {
  const seen = unexpected;
  unexpected = [];
  return seen;
}

// While signed in the console asks GET /auth/session every minute (Phase
// 6a-1): unless a test answers it, it hears the stored account with a session
// that lasts - or a 401 when nobody is signed in.
const SESSION = "GET /api/v1/auth/session";
function lastingSession() {
  const profile = JSON.parse(localStorage.getItem("phish_session") || "null");
  if (!profile) return { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } };
  const now = Date.now();
  const at = (ms) => new Date(now + ms).toISOString();
  return { body: { role: profile.role, tenant_id: profile.tenant_id, email: profile.email,
                   department_scope: profile.department_scope ?? null,
                   signed_in_until: at(8 * 3600_000), idle_until: at(30 * 60_000), now: at(0) } };
}

// The Account view shows the person's Security page (Phase 7a): unless a test
// answers it, it lists this sign-in and nothing else.
const SECURITY = "GET /api/v1/security";
function quietSecurityPage() {
  const now = new Date().toISOString();
  return { body: { sessions: [{ id: "s-this", app: "console", this_one: true, browser: null, network: null,
                                signed_in_at: now, last_seen_at: now }],
                   unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] } };
}

export function fakeServer(routes = {}) {
  const table = Object.fromEntries(
    Object.entries(routes).map(([k, v]) => [k, Array.isArray(v) ? [...v] : v]));
  if (!(SESSION in table)) table[SESSION] = lastingSession;
  if (!(SECURITY in table)) table[SECURITY] = quietSecurityPage;
  const requests = [];
  const fetch = vi.fn(async (url, opts = {}) => {
    const method = (opts.method || "GET").toUpperCase();
    const where = new URL(String(url), "http://console.test");
    const key = `${method} ${where.pathname}`;
    const request = {
      method, path: where.pathname, query: where.searchParams,
      body: opts.body, headers: opts.headers || {},
      json: () => JSON.parse(opts.body),
      form: () => new URLSearchParams(opts.body),
    };
    requests.push(request);
    let answer = table[key];
    if (answer === undefined) {
      unexpected.push(key);
      return reply({ status: 599, body: { detail: `unexpected request ${key}` } });
    }
    if (Array.isArray(answer)) answer = answer.length > 1 ? answer.shift() : answer[0];
    if (typeof answer === "function") answer = await answer(request);
    return reply(answer);
  });
  vi.stubGlobal("fetch", fetch);
  return {
    requests,
    on(key, answer) { table[key] = Array.isArray(answer) ? [...answer] : answer; },
    sent(key) { return requests.filter((r) => `${r.method} ${r.path}` === key); },
  };
}

function reply({ status = 200, body = {}, headers = {} } = {}) {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json", ...headers },
  });
}

// A promise the test settles by hand - holds a request open (busy states).
export function deferred() {
  let resolve;
  const promise = new Promise((r) => { resolve = r; });
  return { promise, resolve };
}

// What a successful sign-in leaves in localStorage (api.js setSession).
export function signIn(profile) {
  localStorage.setItem("phish_session", JSON.stringify({
    role: "org_admin", tenant_id: "t1", email: "admin@example.test",
    department_scope: null, ...profile,
  }));
}

// Where a signed-in console keeps the person's own things (email, role, Account, Sign out) and the views'
// tabs - found by their names wherever the layout puts them (Phase 8, S1), never on the whole screen. The tabs'
// navigation is named "Pages", as the portal's (N1120 - it was "Sections"; the helper keeps its name).
export const accountBlock = () => screen.getByRole("group", { name: "Your account" });
export const sections = () => screen.getByRole("navigation", { name: "Pages" });

// The two steps of a sign-in that goes through (Phase 6b): the password is
// answered "the code comes next" (nobody is signed in yet), each code with
// the next of `profiles` (the last one repeats).
export const LOGIN = "POST /api/v1/auth/login";
export const CODE = "POST /api/v1/auth/login/code";
export const inMinutes = (min) => new Date(Date.now() + min * 60_000).toISOString();
export function signInSteps(...profiles) {
  return {
    [LOGIN]: (request) => ({ body: { next: "code", expires_at: inMinutes(5),
                                     email: request.form().get("username") } }),
    [CODE]: profiles.map((profile) => ({ body: profile })),
  };
}

// The backend's check of an authenticator's code (mfa.py _use_step): each
// code's time step is taken once, and never an earlier one after a later -
// a code that is not taken is a miss on the account's lock. Here a code IS
// its time step ("100" before "101").
export function authenticator() {
  const app = { last: -1, misses: 0 };
  app.take = (code) => {
    const step = Number(code);
    if (step <= app.last) {
      app.misses += 1;
      return false;
    }
    app.last = step;
    return true;
  };
  return app;
}

// At the code step: types the authenticator's code and sends it.
export async function typeCode(user, code = "123456") {
  await user.type(await screen.findByLabelText("Code from your authenticator app"), code);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

// The password form's notice as a screen reader is told it (the browser look's
// BD50-1, N904): the "Sign in" heading - the focus goes there as the form
// appears - is described by the notice's whole text, and no live region holds
// it (that would be a second telling). Returns the heading.
export async function noticeTold(text) {
  const heading = await screen.findByRole("heading", { name: "Sign in" });
  await waitFor(() => expect(heading).toHaveAccessibleDescription(text));
  const live = [...document.querySelectorAll("[role='status'], [role='alert'], [aria-live]")]
    .filter((region) => region.textContent.includes(text));
  expect(live.map((region) => region.outerHTML), "the notice is in no live region").toEqual([]);
  return heading;
}
// What a signed-out screen has to tell when it appears (BD50-1's way - J2, N905): its heading - the focus goes
// there (AuthCard) - is described by it (holds `text`, as toHaveTextContent did), and no live region holds it.
export async function screenTold(text) {
  const heading = await waitFor(() => {
    const h = document.querySelector("h1[aria-describedby]");
    expect(h, "a heading described by what the screen tells").not.toBeNull();
    expect(h).toHaveAccessibleDescription(expect.stringContaining(text));
    return h;
  });
  const live = [...document.querySelectorAll("[role='status'], [role='alert'], [aria-live]")]
    .filter((region) => region.textContent.includes(text));
  expect(live.map((region) => region.outerHTML), "what the screen tells is in no live region").toEqual([]);
  return heading;
}
// ... and a password form with no notice: its heading is described by nothing, and no notice is shown.
export function noNotice() {
  const heading = screen.getByRole("heading", { name: "Sign in" });
  expect(heading).not.toHaveAttribute("aria-describedby");
  expect(heading.closest("main").querySelector(".banner")).toBeNull();
}

// A live region present from the start (role status / alert) that now says
// `text` - or anything at all when no text is given. The console may hold
// more than one region of a role - App's running-session line is an alert
// region from the start (review FX45): the one that says it.
export function announced(role, text) {
  return waitFor(() => {
    const regions = screen.getAllByRole(role);
    const saying = regions.filter((region) => (text === undefined ? region.textContent !== ""
      : region.textContent.replace(/\s+/g, " ").includes(text)));
    expect(saying, `a ${role} region saying ${text === undefined ? "anything" : JSON.stringify(text)} - `
      + `they say ${JSON.stringify(regions.map((region) => region.textContent))}`).not.toEqual([]);
  });
}
