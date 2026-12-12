// Phase 8, the user's Gate 2 choice G1a, the real console (plan_p8_g1.md, its security review, section 7): a page the
// browser gives back from its back-forward cache - left for another site, then Back - is covered until the server
// confirms the sign-in for this tab's account, by a session question asked AFTER the return. Its 200 uncovers, the
// focus back where it was; a question sent before the page was left, or a "Stay" answered late, never does; an end
// or another account shows its own screen; no answer, or Block, leaves the cover saying so; the code question shows
// above the cover and its right code uncovers at once; keys reach nothing hidden. Only fetch is replaced; the page's
// leaving and return are the browser's `pagehide` / `pageshow` events, as main.jsx's installAway() hears them.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { COVER_ASKING, COVER_NO_ANSWER, installAway, isCovered, screenReplaced, showingAccount } from "./away.js";
import DrawFailed from "./components/DrawFailed.jsx";
import { accountBlock, deferred, fakeServer, signIn } from "./test/server.js";

installAway();
const D = "/api/v1/tenants/t1/dashboard";
const SESSION = "GET /api/v1/auth/session";
const KEEPALIVE = "POST /api/v1/auth/session/keepalive";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const at = (ms) => new Date(Date.now() + ms).toISOString();
const lasting = (email = ANA.email, idle = 30 * 60_000) => ({ body: { role: "org_admin", tenant_id: "t1", email,
  department_scope: null, signed_in_until: at(8 * 3600_000), idle_until: at(idle), now: at(0) } });
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve it. "
  + "Your administrators have been told.";
const page = (type, persisted) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: persisted });
  return e;
};
const leave = () => act(async () => { window.dispatchEvent(page("pagehide", true)); });
const comeBack = () => act(async () => { window.dispatchEvent(page("pageshow", true)); });
const cover = () => document.querySelector(".away-cover");
const said = () => cover().querySelector("[role=status]").textContent;

async function signedIn(routes = {}) {
  window.history.replaceState(null, "", "/#/");
  signIn(ANA);
  const server = fakeServer({ [`GET ${D}/summary`]: { body: SCORES }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: [] },
    "GET /api/v1/setup/status": { body: { needed: false } }, [CONFIRM]: { body: { status: "ok" } }, ...routes });
  render(<App />);
  await screen.findByText("Employees scored");
  await waitFor(() => expect(server.sent(SESSION).length).toBeGreaterThan(0));
  return { server, user: userEvent.setup() };
}
// the session question asked after the return, held open: answered by the test
function heldQuestion(server) {
  const held = deferred();
  server.on(SESSION, () => held.promise);
  return held;
}
// the page's visibility as the browser says it (jsdom's own: "visible")
const seenAs = (state) => Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
afterEach(() => {
  delete document.visibilityState;
  screenReplaced();
});

describe("Back from the cache: covered until the server says this account is still signed in (R1-R3)", () => {
  test("covered as the page is left and again as it comes back; asked once at once; its 200 uncovers - the focus "
    + "back where it was", async () => {
    const { server } = await signedIn();
    const search = screen.getByRole("button", { name: /^Search/ });
    search.focus();
    await leave();
    expect(isCovered()).toBe(true);
    const held = heldQuestion(server);
    const asked = server.sent(SESSION).length;
    await comeBack();
    expect(isCovered()).toBe(true);
    expect(server.sent(SESSION)).toHaveLength(asked + 1);
    expect(within(cover()).getByRole("heading", { level: 1 })).toHaveFocus();
    // B8b-LN2-1, B8b-LN2-2: the cover is the page's one alertdialog, named by its heading; its line emptied at the
    // return and written again 100 ms later
    expect(screen.getByRole("alertdialog", { name: "Checking your sign-in" })).toBe(cover());
    expect(said()).toBe("");
    await waitFor(() => expect(said()).toBe(COVER_ASKING));
    await act(async () => { held.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
    expect(search).toHaveFocus();
  });

  test("N2416 (B8-LN-1): the cover's heading takes the focus as the page is left - in the handler, before the browser "
    + "keeps the page: nothing of the page holds it at the return; the 200 gives it back", async () => {
    const { server } = await signedIn();
    const search = screen.getByRole("button", { name: /^Search/ });
    search.focus();
    await leave();
    const title = within(cover()).getByRole("heading", { level: 1 });
    expect(title).toHaveFocus();
    const held = heldQuestion(server);
    await comeBack();
    expect(title).toHaveFocus();
    await act(async () => { held.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
    expect(search).toHaveFocus();
  });

  test("an answer to a question sent before the page was left never uncovers", async () => {
    const { server } = await signedIn();
    const before = deferred();
    server.on(SESSION, () => before.promise);
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });   // asked, not answered
    await leave();
    const after = heldQuestion(server);
    await comeBack();
    await act(async () => { before.resolve(lasting()); });
    await new Promise((resolve) => { setTimeout(resolve, 50); });
    expect(isCovered()).toBe(true);
    await act(async () => { after.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
  });

  test("\"Stay\" pressed before the page was left and answered after it came back never uncovers - the next "
    + "question is asked at once and its 200 does", async () => {
    const stay = deferred();
    const { server, user } = await signedIn({ [SESSION]: lasting(ANA.email, 90_000), [KEEPALIVE]: () => stay.promise });
    await user.click(await screen.findByRole("button", { name: /Stay signed in/ }));
    await leave();
    const held = heldQuestion(server);
    await comeBack();
    const asked = server.sent(SESSION).length;
    await act(async () => { stay.resolve(lasting()); });
    await new Promise((resolve) => { setTimeout(resolve, 50); });
    expect(isCovered()).toBe(true);
    await waitFor(() => expect(server.sent(SESSION).length).toBeGreaterThan(asked));
    await act(async () => { held.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
  });
});

test("N2405 (S58-3): the half-second question of a page already hidden - its 200 leaves the cover; shown again, the "
  + "page asks and that 200 uncovers", async () => {
  const { server } = await signedIn();
  seenAs("hidden");
  await leave();
  const asked = server.sent(SESSION).length;
  await act(async () => { await new Promise((resolve) => { setTimeout(resolve, 700); }); });
  expect(server.sent(SESSION)).toHaveLength(asked + 1);            // N2308's question went, and was answered 200
  expect(isCovered()).toBe(true);                                   // ... while the page was hidden
  seenAs("visible");
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
  await waitFor(() => expect(isCovered()).toBe(false));
  expect(server.sent(SESSION)).toHaveLength(asked + 2);
});

describe("the tab stops being an account's page: its own screen, uncovered (R4)", () => {
  test("the sign-in ended meanwhile: the signed-out screen, no cover", async () => {
    const { server } = await signedIn();
    await leave();
    server.on(SESSION, { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
    await comeBack();
    expect(await screen.findByRole("heading", { name: "You are signed out" })).toBeInTheDocument();
    expect(isCovered()).toBe(false);
  });

  test("another account signed in at this browser meanwhile: its screen, no cover", async () => {
    const { server } = await signedIn();
    await leave();
    server.on(SESSION, lasting("ben@example.test"));
    await comeBack();
    expect(await screen.findByRole("heading", { name: "Signed in to another account" })).toBeInTheDocument();
    expect(isCovered()).toBe(false);
  });
});

describe("no usable answer: covered, and it says so (R6)", () => {
  test("the server does not answer: the second sentence and Try again - which asks at once", async () => {
    const { server, user } = await signedIn();
    await leave();
    server.on(SESSION, { status: 502, body: { detail: "Bad gateway" } });
    await comeBack();
    await waitFor(() => expect(said()).toBe(COVER_NO_ANSWER));
    expect(isCovered()).toBe(true);
    server.on(SESSION, lasting());
    await user.click(within(cover()).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(isCovered()).toBe(false));
  });

  test("N2403: the question asked at the return has no answer for 10 seconds - the cover says so, with Try again; the "
    + "question stays on its way and its late 200 uncovers", async () => {
    const { server } = await signedIn();
    await leave();
    const held = heldQuestion(server);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      await comeBack();
      await act(async () => { vi.advanceTimersByTime(9_999); });
      expect(said()).toBe(COVER_ASKING);
      await act(async () => { vi.advanceTimersByTime(1); });
      expect(said()).toBe(COVER_NO_ANSWER);
      expect(within(cover()).getByRole("button", { name: "Try again" })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
    expect(isCovered()).toBe(true);
    await act(async () => { held.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
  });

  test("N2403: an answer within the 10 seconds is no silence - Block's sentence stays; a 200 on a hidden page is an "
    + "answer: nothing said", async () => {
    const { server } = await signedIn();
    await leave();
    server.on(SESSION, { status: 401, body: { detail: OUTSIDE, code: "outside_country" } });
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      await comeBack();
      await act(async () => { vi.advanceTimersByTime(1); });
      expect(said()).toBe(OUTSIDE);
      await act(async () => { vi.advanceTimersByTime(10_000); });
      expect(said()).toBe(OUTSIDE);
      server.on(SESSION, lasting());
      seenAs("hidden");
      await leave();
      await comeBack();                                             // asked, answered 200 - while hidden: covered
      await act(async () => { vi.advanceTimersByTime(10_000); });
      expect(isCovered()).toBe(true);
      expect(said()).toBe(COVER_ASKING);
    } finally {
      vi.useRealTimers();
    }
  });

  test("Block refuses this network: the server's own sentence on the cover", async () => {
    const { server } = await signedIn();
    await leave();
    server.on(SESSION, { status: 401, body: { detail: OUTSIDE, code: "outside_country" } });
    await comeBack();
    await waitFor(() => expect(said()).toBe(OUTSIDE));
    expect(isCovered()).toBe(true);
    expect(screen.queryByRole("heading", { name: "You are signed out" })).toBeNull();
  });
});

test("the code question shows above the cover; its right code uncovers at once - no timer (R5)", async () => {
  const { server, user } = await signedIn();
  await leave();
  server.on(SESSION, [{ status: 401, body: { detail: "This sign-in is being used from a network it has not used "
    + "before. Type the code from your authenticator app to go on.", code: "confirm_again" } }, lasting()]);
  await comeBack();
  const box = await screen.findByRole("dialog", { name: "Type your code to go on" });
  expect(box).toHaveClass("over-cover");
  const field = within(box).getByLabelText("Code from your authenticator app");
  await waitFor(() => expect(field).toHaveFocus());
  expect(isCovered()).toBe(true);
  await user.type(field, "123456");
  await user.click(within(box).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(isCovered()).toBe(false));
  expect(server.sent(CONFIRM)).toHaveLength(1);
});

test("N2410 (F59r-6): the code question closes while the page is still covered - the focus goes to the cover's "
  + "heading, not to a control under it; the 200 then gives the page back", async () => {
  let paused = false;
  let confirmed = false;
  const held = deferred();
  const { server, user } = await signedIn({
    [SESSION]: () => (confirmed ? held.promise : paused ? { status: 401, body: { detail: "This sign-in is being used "
      + "from a network it has not used before. Type the code from your authenticator app to go on.",
    code: "confirm_again" } } : lasting()),
    [CONFIRM]: () => { confirmed = true; return { body: { status: "ok" } }; } });
  const search = screen.getByRole("button", { name: /^Search/ });
  search.focus();
  paused = true;                                                    // the next question is paused for the code
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
  const box = await screen.findByRole("dialog", { name: "Type your code to go on" });   // asked before the page left
  const field = within(box).getByLabelText("Code from your authenticator app");
  await waitFor(() => expect(field).toHaveFocus());
  await leave();
  await comeBack();
  expect(isCovered()).toBe(true);
  expect(field).toHaveFocus();
  await user.type(field, "123456");
  await user.click(within(box).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Type your code to go on" })).toBeNull());
  expect(isCovered()).toBe(true);                                   // the question that goes now is held
  // the dialog gave the focus back to its opener - hidden under the cover (a browser drops it to the body)
  expect(within(cover()).getByRole("heading", { level: 1 })).toHaveFocus();
  await act(async () => { held.resolve(lasting()); });
  await waitFor(() => expect(isCovered()).toBe(false));
  expect(search).toHaveFocus();                                     // the place it had, given back
  expect(server.sent(CONFIRM)).toHaveLength(1);
});

test("keys under the cover reach nothing hidden: the search left open stays open - Escape and Ctrl+K do nothing",
  async () => {
    const { server, user } = await signedIn({ [`GET ${D}/employees`]: { body: [] },
      "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    await screen.findByRole("dialog", { name: "Search the console" });
    await leave();
    heldQuestion(server);
    await comeBack();
    await user.keyboard("{Escape}");
    await user.keyboard("{Control>}k{/Control}");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
    expect(isCovered()).toBe(true);
  });

test("N2404 (F58r-6): a hidden control that kept the focus under the cover is never pressed - Enter and Space on "
  + "\"Sign out\" sign nobody out", async () => {
  const { server, user } = await signedIn({ "POST /api/v1/auth/logout": { status: 204 } });
  heldQuestion(server);
  const signOut = within(accountBlock()).getByRole("button", { name: "Sign out" });
  signOut.focus();
  await leave();                                                    // a pagehide that led nowhere
  // the cover takes the focus as it is set (N2416); should a control under it still hold it (jsdom lets a hidden one
  // take it - a browser's focus fix-up would not), its keys press nothing
  signOut.focus();
  await user.keyboard("{Enter}");
  await user.keyboard(" ");
  await new Promise((resolve) => { setTimeout(resolve, 50); });
  expect(server.sent("POST /api/v1/auth/logout")).toHaveLength(0);
  expect(isCovered()).toBe(true);
});

test("a page that could not be drawn under the cover: its card takes the page's place - uncovered (change 10)", () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  showingAccount(true);
  window.dispatchEvent(page("pagehide", true));
  expect(isCovered()).toBe(true);
  function Broken() { throw new Error("drawing failed"); }
  render(<DrawFailed><Broken /></DrawFailed>);
  expect(screen.getByRole("heading", { name: "This page could not be shown" })).toBeInTheDocument();
  expect(isCovered()).toBe(false);
  vi.restoreAllMocks();
});
