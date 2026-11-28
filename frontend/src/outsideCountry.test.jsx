// A network outside the countries the organisation trusts (Phase 7b, N190,
// N192; step 8 item 1). Under Block the server refuses a signed-in request
// from such a network - a 401 `outside_country`, which is NOT an end: nothing
// is signed out, the console says the server's sentence, and the next request
// from a trusted network simply works. The code to go on (confirmNetwork) is
// refused the same way, before any code is looked at - its question stays. At
// a sign-in, Block's 403 `needs_approval` has ended that sign-in: back to the
// password, saying why. Only fetch is replaced (src/test/server.js).
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { ApiError, confirmNetwork, getSession, getSummary, pendingQuestion, setSession,
         whoseSessionNow } from "./api.js";
import Entrance from "./components/Entrance.jsx";
import { CODE, LOGIN, fakeServer, inMinutes, noticeTold, signIn, typeCode } from "./test/server.js";

const SUMMARY = "GET /api/v1/tenants/t1/dashboard/summary";
// a summary as the overview reads one (its reads are checked - K2): sent here as any read that goes through
const SCORED = { scored: 3, campaigns: 0, mean_hrs: 0, max_hrs: 0, mean_susceptibility: 0,
                 employees_with_breached_submission: 0 };
const SESSION = "GET /api/v1/auth/session";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const OUTSIDE_SAID = "This network is outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told.";
const OUTSIDE = { status: 401, body: { detail: OUTSIDE_SAID, code: "outside_country" } };
const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const PAUSED = { status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } };
const OK = { body: { status: "ok" } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

let listening = [];
function heard(name) {
  const fn = vi.fn();
  window.addEventListener(name, fn);
  listening.push([name, fn]);
  return fn;
}
afterEach(() => {
  listening.forEach(([name, fn]) => window.removeEventListener(name, fn));
  listening = [];
});

// The tab is shown again (api.js shownAgain - a paused read is asked again).
function shownAgain() {
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
}

describe("a request refused on a network outside the trusted countries", () => {
  test("is no end: nobody is signed out - it fails with the server's sentence, and the console hears it",
    async () => {
      setSession(ANA);
      const ended = heard("phish-unauthorized");
      const outside = heard("phish-outside-country");
      fakeServer({ [SUMMARY]: OUTSIDE });
      const err = await getSummary("t1").catch((e) => e);
      expect(err).toBeInstanceOf(ApiError);
      expect([err.status, err.code, err.message]).toEqual([401, "outside_country", OUTSIDE_SAID]);
      expect(ended).not.toHaveBeenCalled();
      expect(getSession()).toEqual(ANA);
      expect(outside).toHaveBeenCalledTimes(1);
      expect(outside.mock.calls[0][0].detail).toEqual({ sentence: OUTSIDE_SAID });
    });

  test("the next request that goes through - from a trusted network - ends it, once", async () => {
    setSession(ANA);
    const over = heard("phish-outside-over");
    const server = fakeServer({ [SUMMARY]: [OUTSIDE, { body: SCORED }] });
    await getSummary("t1").catch(() => {});
    expect(over).not.toHaveBeenCalled();
    expect(await getSummary("t1")).toEqual(SCORED);
    expect(over).toHaveBeenCalledTimes(1);
    expect(await getSummary("t1")).toEqual(SCORED);
    expect(over).toHaveBeenCalledTimes(1);            // said once, not at every request
    expect(server.sent(SUMMARY)).toHaveLength(3);
  });

  test("a sign-out ends it too: the next account starts with nothing said", async () => {
    setSession(ANA);
    const over = heard("phish-outside-over");
    fakeServer({ [SUMMARY]: OUTSIDE });
    await getSummary("t1").catch(() => {});
    setSession(null);
    expect(over).toHaveBeenCalledTimes(1);
  });

  test("the code to go on is refused the same way, before any code is looked at: the question stays",
    async () => {
      setSession(ANA);
      document.cookie = "pa_csrf=the-session-proof; path=/";
      const ended = heard("phish-unauthorized");
      heard("phish-confirm-again");
      const server = fakeServer({ [SUMMARY]: [PAUSED, { body: SCORED }], [CONFIRM]: [OUTSIDE, OK] });
      const answer = getSummary("t1");
      await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
      const err = await confirmNetwork("123456").catch((e) => e);
      expect([err.status, err.code, err.message]).toEqual([401, "outside_country", OUTSIDE_SAID]);
      expect(ended).not.toHaveBeenCalled();
      expect(getSession()).toEqual(ANA);
      expect(pendingQuestion()).not.toBeNull();        // the paused request still waits for the code
      await confirmNetwork("654321");                   // ... which comes from a trusted network
      expect(await answer).toEqual(SCORED);
      expect(server.sent(CONFIRM)).toHaveLength(2);
    });

  test("a paused read asked again when the tab is shown, refused there: no end - the question stays", async () => {
    setSession(ANA);
    const ended = heard("phish-unauthorized");
    const outside = heard("phish-outside-country");
    heard("phish-confirm-again");
    const server = fakeServer({ [SUMMARY]: [PAUSED, OUTSIDE] });
    getSummary("t1").catch(() => {});
    await vi.waitFor(() => expect(pendingQuestion()).not.toBeNull());
    shownAgain();
    await vi.waitFor(() => expect(outside).toHaveBeenCalledTimes(1));
    expect(server.sent(SUMMARY)).toHaveLength(2);
    expect(ended).not.toHaveBeenCalled();
    expect(getSession()).toEqual(ANA);
    expect(pendingQuestion()).not.toBeNull();
  });

  test("asked whose the session is, a refusal on this network is still this account's", async () => {
    fakeServer({ [SESSION]: OUTSIDE });
    expect(await whoseSessionNow("ana@example.test")).toBe("mine");
  });
});

const dashboard = (answer) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, answer]));

test("the console says the server's sentence while this network is refused, stays signed in, and drops it once a "
  + "request goes through", async () => {
  signIn(ANA);
  const server = fakeServer({ ...dashboard(OUTSIDE), [SESSION]: OUTSIDE });
  render(<App />);
  // seen in the page and said by an alert region outside it (FR1, RS2 - changed on purpose: one element was both)
  const said = (await screen.findAllByText(OUTSIDE_SAID)).find((el) => el.getAttribute("role") === "alert");
  expect(said).toBeDefined();
  expect(said.closest("main")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Sign in" })).toBeNull();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
  expect(getSession()).toEqual(ANA);
  server.on(SUMMARY, { body: SCORED });
  await getSummary("t1");
  await waitFor(() => expect(screen.queryAllByText(OUTSIDE_SAID)).toEqual([]));
  expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
});

// --- at a sign-in: Block stopped it (403 needs_approval) - it has ended -------------------------
const STATUS = "GET /api/v1/setup/status";
const START = "POST /api/v1/auth/totp/start";
const TOTP_CONFIRM = "POST /api/v1/auth/totp/confirm";
const NEEDS_SAID = "This sign-in is from outside the countries your organisation trusts. An administrator must "
  + "approve it. Your administrators have been told - sign in again once they have approved it.";
const NEEDS = { status: 403, body: { detail: NEEDS_SAID, code: "needs_approval" } };
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const TITLES = { code: "Enter your code", set_up: "Set up two-step sign-in" };

async function atSecondStep(next, routes) {
  const server = fakeServer({ [STATUS]: { body: { needed: false } },
                              [LOGIN]: { body: { next, expires_at: inMinutes(5), email: "op@example.test" } },
                              ...routes });
  const onSession = vi.fn();
  const user = userEvent.setup();
  render(<Entrance onSession={onSession} />);
  await user.type(await screen.findByLabelText("Email"), "op@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: TITLES[next] });
  return { server, onSession, user };
}

describe("a sign-in Block stopped (403 needs_approval) has ended", () => {
  test("at the code step: back to the password, saying the server's sentence", async () => {
    const { onSession, user } = await atSecondStep("code", { [CODE]: NEEDS });
    await typeCode(user, "123456");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await noticeTold(NEEDS_SAID);
    expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");
    expect(onSession).not.toHaveBeenCalled();
  });

  test("at the set-up's code: the same", async () => {
    const { onSession, user } = await atSecondStep("set_up", { [START]: { body: KEY }, [TOTP_CONFIRM]: NEEDS });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await noticeTold(NEEDS_SAID);
    expect(onSession).not.toHaveBeenCalled();
  });
});
