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

export function fakeServer(routes = {}) {
  const table = Object.fromEntries(
    Object.entries(routes).map(([k, v]) => [k, Array.isArray(v) ? [...v] : v]));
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

// A live region present from the start (role status / alert) that now says
// `text` - or anything at all when no text is given.
export function announced(role, text) {
  return waitFor(() => {
    const region = screen.getByRole(role);
    if (text === undefined) expect(region).not.toBeEmptyDOMElement();
    else expect(region).toHaveTextContent(text);
  });
}
