// Phase 8, the review's R56b-5 (older - FX15, 9 Oct) with the manager's call N1820: "You are still signed in - the
// console was used in another tab or window." is said when "Still there?" goes away by itself (another tab kept the
// session). The note was kept in the console's state and its region drawn with the console - so it was said again at
// the next sign-in in the tab, another account's too, about a session that is gone, and after an account link's page
// was cancelled. Now it belongs to the sign-in it was said for: it goes once the console stops showing - a sign-out,
// the server's end, an account link's page. Only fetch and the clock are replaced.
import process from "node:process";
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { CODE, LOGIN, accountBlock, fakeServer, signIn } from "./test/server.js";

const MIN = 60_000;
const T0 = Date.parse("2026-10-09T09:00:00Z");
const iso = (ms) => new Date(ms).toISOString();
const never = () => new Promise(() => {});
const wait = (ms) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const at = (ms) => wait(ms - Date.now());              // move the browser's clock to `ms`
const NOTE = "You are still signed in - the console was used in another tab or window.";
const note = () => document.querySelector(".still-signed-in");

// the server: one session at a time, its last activity `seen` (another tab's keepalive moves it), its 8-hour end far
const session = { seen: T0, email: "ana@example.test" };
function server(routes = {}) {
  const until = iso(T0 + 8 * 60 * MIN);
  const profile = () => ({ role: "org_admin", tenant_id: "t1", email: session.email, department_scope: null,
                           signed_in_until: until });
  return fakeServer({
    "GET /api/v1/auth/session": () => ({ body: { ...profile(), idle_until: iso(session.seen + 30 * MIN),
                                                 now: iso(Date.now()) } }),
    [LOGIN]: (request) => {
      session.email = request.form().get("username");
      return { body: { next: "code", expires_at: iso(Date.now() + 5 * MIN), email: session.email } };
    },
    [CODE]: () => {
      session.seen = Date.now();
      return { body: { ...profile(), recovery_codes_left: null } };
    },
    "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
    "GET /api/v1/setup/status": { body: { needed: false } },
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, never])),
    ...routes,
  });
}
// Signs in at the password form on screen: the password, then the code.
async function signInAs(email) {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a long passphrase here" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
  fireEvent.change(screen.getByLabelText("Code from your authenticator app"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await wait(0);
}
// Ana signed in; "Still there?" asked, then gone by itself - another tab kept the session: the note said
async function noteSaid(routes) {
  server(routes);
  render(<App />);
  await wait(0);
  await at(T0 + 28 * MIN);
  expect(screen.getByRole("alertdialog", { name: "Still there?" })).toBeInTheDocument();
  session.seen = T0 + 28 * MIN + 5000;                 // another tab's keepalive
  await wait(15_000);
  await wait(200);
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(note()).toHaveTextContent(NOTE);
}

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  session.seen = T0;
  session.email = "ana@example.test";
  signIn({ email: "ana@example.test" });
  window.history.replaceState(null, "", "/");
});
afterEach(() => {
  vi.useRealTimers();
  process.env.TZ = TZ;
});

describe("\"You are still signed in\" belongs to the sign-in it was said for (R56b-5, N1820)", () => {
  test("signed out, then another account signs in in the tab: the note is not said to them", async () => {
    await noteSaid();
    fireEvent.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await wait(0);
    await signInAs("bo@example.test");
    await wait(200);                                    // past the moment a region drawn with words is filled
    expect(within(accountBlock()).getByText("bo@example.test")).toBeInTheDocument();
    expect(note()).toBeEmptyDOMElement();
  });

  test("... the same account signed in again: not said either - that session is gone", async () => {
    await noteSaid();
    fireEvent.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await wait(0);
    await signInAs("ana@example.test");
    await wait(200);
    expect(note()).toBeEmptyDOMElement();
  });

  test("an account link's page cancelled: the console shows again - the note is not said again", async () => {
    await noteSaid({ "POST /api/v1/account/link/inspect": { body: { purpose: "invite",
      email: "new.person@example.test", organisation: "Contoso", expires_at: iso(T0 + 60 * MIN) } } });
    await act(async () => { window.location.hash = "#link=violet-harbor-ceramic-47"; });
    await wait(0);
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await wait(200);
    expect(within(accountBlock()).getByText("ana@example.test")).toBeInTheDocument();
    expect(note()).toBeEmptyDOMElement();
  });
});
