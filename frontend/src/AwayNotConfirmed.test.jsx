// Phase 8, the fix round of chat 59 - the security review's S58-1 (MEDIUM; brief_p8_c59.md item 1): from the moment a
// console page is covered until the session question's 200 for the number that holds takes the cover away, the page
// is NOT CONFIRMED. A screen in the account's place may lower the cover - an account link's page pasted into the
// address, the "Signing out" card - but confirms nothing: when the account's screens are drawn again from memory (the
// link's Cancel, its damaged page's "Go to sign in", a sign-out the server answered busy) the cover is set again
// first, and only the 200 of the watch's question at its restart takes it away; no answer - the cover says so, with
// "Try again"; Block - the server's own sentence. A sign-in is the server's own answer for its account: the console it
// opens is not covered. A page never covered covers nothing. Only fetch is replaced; the page's leaving and return are
// the browser's `pagehide` / `pageshow`, as main.jsx's installAway() hears them.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { COVER_ASKING, COVER_NO_ANSWER, COVER_TITLE, installAway, isCovered, screenReplaced } from "./away.js";
import { deferred, fakeServer, signIn, signInSteps, typeCode } from "./test/server.js";

installAway();
const D = "/api/v1/tenants/t1/dashboard";
const SESSION = "GET /api/v1/auth/session";
const LOGOUT = "POST /api/v1/auth/logout";
const CONFIRM = "POST /api/v1/auth/session/confirm";
const INSPECT = "POST /api/v1/account/link/inspect";
const COMPLETE = "POST /api/v1/account/link/complete";
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const NEW_PERSON = "new.person@example.test";
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };
const at = (ms) => new Date(Date.now() + ms).toISOString();
const lasting = (email = ANA.email) => ({ body: { ...ANA, email, signed_in_until: at(8 * 3600_000),
  idle_until: at(30 * 60_000), now: at(0) } });
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve it. "
  + "Your administrators have been told.";
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const page = (type) => {
  const e = new Event(type);
  Object.defineProperty(e, "persisted", { value: true });
  return e;
};
const leave = () => act(async () => { window.dispatchEvent(page("pagehide")); });
const comeBack = () => act(async () => { window.dispatchEvent(page("pageshow")); });
const cover = () => document.querySelector(".away-cover");
const said = () => cover().querySelector("[role=status]").textContent;
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
// the account's screens are in the page: the rail's e-mail
const accountDrawn = () => document.querySelector(".account .email") !== null;

async function signedIn(routes = {}) {
  window.history.replaceState(null, "", "/#/");
  signIn(ANA);
  const server = fakeServer({ [`GET ${D}/summary`]: { body: SCORES }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: [] },
    "GET /api/v1/setup/status": { body: { needed: false } }, [CONFIRM]: { body: { status: "ok" } },
    [INSPECT]: { body: { purpose: "invite", email: NEW_PERSON, organisation: "Contoso",
                         expires_at: "2026-10-01T09:30:00Z" } }, ...routes });
  render(<App />);
  await screen.findByText("Employees scored");
  await waitFor(() => expect(server.sent(SESSION).length).toBeGreaterThan(0));
  return { server, user: userEvent.setup() };
}
// left, and back with Back: covered, the question asked at the return held open (answered by the test)
async function coveredAtReturn(server) {
  await leave();
  const held = deferred();
  server.on(SESSION, () => held.promise);
  await comeBack();
  expect(isCovered()).toBe(true);
  return held;
}
// an account link pasted into this tab's address: a same-document move - its page takes the tab
async function linkPasted(hash = "#link=violet-harbor-ceramic-47") {
  await act(async () => { window.location.hash = hash; });
  await settle();
}
// every state the page passes through, seen after each change (a MutationObserver): {account drawn, covered}
function everyState() {
  const states = [];
  const observer = new MutationObserver(() => states.push({ account: accountDrawn(), covered: isCovered() }));
  observer.observe(document.documentElement, { subtree: true, childList: true, attributes: true,
                                               attributeFilter: ["data-away"] });
  return () => {
    observer.disconnect();
    return states;
  };
}
afterEach(() => screenReplaced());

describe("a link's page pasted into a covered page, then left: the account's screens covered again (S58-1)", () => {
  test("the link's page shows uncovered; its Cancel draws the console covered, before anything is answered - asked "
    + "once; the answer to the question asked before the link never uncovers, the new one's 200 does - the focus on "
    + "the view's name", async () => {
    const { server, user } = await signedIn();
    const before = await coveredAtReturn(server);
    const seen = everyState();
    await linkPasted();
    await screen.findByLabelText("New password");
    expect(isCovered()).toBe(false);                                 // the link's page holds nothing of the account
    const again = deferred();
    server.on(SESSION, () => again.promise);
    const asked = server.sent(SESSION).length;
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(accountDrawn()).toBe(true);                               // drawn from memory - under the cover
    expect(isCovered()).toBe(true);
    expect(cover().hidden).toBe(false);
    expect(cover().querySelector("h1")).toHaveTextContent(COVER_TITLE);
    expect(said()).toBe(COVER_ASKING);
    expect(within(cover()).getByRole("heading", { level: 1 })).toHaveFocus();
    await waitFor(() => expect(server.sent(SESSION)).toHaveLength(asked + 1));
    await act(async () => { before.resolve(lasting()); });
    await settle();
    expect(isCovered()).toBe(true);                                  // asked before the link: never uncovers
    expect(seen().filter((s) => s.account && !s.covered)).toEqual([]);     // never drawn uncovered until the 200
    await act(async () => { again.resolve(lasting()); });
    await waitFor(() => expect(isCovered()).toBe(false));
    expect(screen.getByRole("heading", { level: 1, name: "Overview" })).toHaveFocus();
    expect(server.sent(SESSION)).toHaveLength(asked + 1);            // asked once
  });

  test("no answer to the new question: the cover says the sign-in could not be checked, with Try again - which asks; "
    + "its 200 uncovers", async () => {
    const { server, user } = await signedIn();
    await coveredAtReturn(server);
    await linkPasted();
    await screen.findByLabelText("New password");
    server.on(SESSION, { status: 502, body: { detail: "Bad gateway" } });
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await waitFor(() => expect(said()).toBe(COVER_NO_ANSWER));
    expect(isCovered()).toBe(true);
    server.on(SESSION, lasting());
    await user.click(within(cover()).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(isCovered()).toBe(false));
  });

  test("Block refuses the new question: the server's own sentence on the cover, with Try again - still covered",
    async () => {
      const { server, user } = await signedIn();
      await coveredAtReturn(server);
      await linkPasted();
      await screen.findByLabelText("New password");
      server.on(SESSION, { status: 401, body: { detail: OUTSIDE, code: "outside_country" } });
      await user.click(screen.getByRole("button", { name: "Cancel" }));
      await waitFor(() => expect(said()).toBe(OUTSIDE));
      expect(isCovered()).toBe(true);
      expect(within(cover()).getByRole("button", { name: "Try again" })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "You are signed out" })).toBeNull();
    });

  test("a damaged link's page: its \"Go to sign in\" draws the account's screens again - covered until the 200",
    async () => {
      const { server, user } = await signedIn();
      await coveredAtReturn(server);
      await linkPasted("#link=not.a.token");
      await screen.findByRole("heading", { name: "This link cannot be used" });
      expect(isCovered()).toBe(false);
      const again = deferred();
      server.on(SESSION, () => again.promise);
      await user.click(screen.getByRole("button", { name: "Go to sign in" }));
      expect(accountDrawn()).toBe(true);
      expect(isCovered()).toBe(true);
      await act(async () => { again.resolve(lasting()); });
      await waitFor(() => expect(isCovered()).toBe(false));
    });

  test("the link's own end - its password set, the account signed out first: the sign-in screen, never covered; the "
    + "sign-in that follows opens the console uncovered (a sign-in is the server's own answer)", async () => {
    const { server, user } = await signedIn({ [COMPLETE]: { body: { email: NEW_PERSON } }, [LOGOUT]: { status: 204 },
      ...signInSteps({ ...ANA, email: NEW_PERSON, signed_in_until: at(8 * 3600_000) }) });
    await coveredAtReturn(server);
    await linkPasted();
    await user.type(await screen.findByLabelText("New password"), "a long passphrase here");
    await user.type(screen.getByLabelText("Repeat the password"), "a long passphrase here");
    const seen = everyState();
    await user.click(screen.getByRole("button", { name: "Set password" }));
    await screen.findByRole("heading", { name: "Sign in" });
    expect(server.sent(LOGOUT)).toHaveLength(1);
    expect(isCovered()).toBe(false);
    expect(seen().filter((s) => s.covered)).toEqual([]);
    server.on(SESSION, () => new Promise(() => {}));                // its question not answered: nothing to uncover
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    await screen.findByText("Employees scored");
    expect(isCovered()).toBe(false);
  });
});

test("a sign-out the server answers busy, pressed on the code question above the cover: the console comes back "
  + "covered - the code, then its question's 200, uncover", async () => {
  let confirmed = false;
  const { server, user } = await signedIn({
    [LOGOUT]: { status: 503, headers: { "Retry-After": "5" }, body: { detail: "The server is busy." } },
    [CONFIRM]: () => {
      confirmed = true;
      return { body: { status: "ok" } };
    } });
  await leave();
  server.on(SESSION, () => (confirmed ? lasting() : PAUSED));
  await comeBack();
  const box = await screen.findByRole("dialog", { name: "Type your code to go on" });
  await user.click(within(box).getByRole("button", { name: "Sign out" }));
  await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
  await settle();
  expect(accountDrawn()).toBe(true);                                 // the sign-out did not go through: back
  expect(isCovered()).toBe(true);
  const again = await screen.findByRole("dialog", { name: "Type your code to go on" });
  await user.type(within(again).getByLabelText("Code from your authenticator app"), "123456");
  await user.click(within(again).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(isCovered()).toBe(false));
});

test("an end at the return, then a sign-in: the console it opens is not covered", async () => {
  const { server, user } = await signedIn(signInSteps({ ...ANA, signed_in_until: at(8 * 3600_000) }));
  await leave();
  server.on(SESSION, { status: 401, body: { detail: "You are signed out. Sign in to continue.", code: "signed_out" } });
  await comeBack();
  await user.click(await screen.findByRole("button", { name: "Sign in again" }));
  expect(isCovered()).toBe(false);
  server.on(SESSION, () => new Promise(() => {}));                  // its question not answered: nothing to uncover
  await user.type(await screen.findByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await screen.findByText("Employees scored");
  await settle();
  expect(isCovered()).toBe(false);
});

test("confirmed by the 200: an account link's page and its Cancel cover nothing afterwards", async () => {
  const { server, user } = await signedIn();
  const held = await coveredAtReturn(server);
  await act(async () => { held.resolve(lasting()); });
  await waitFor(() => expect(isCovered()).toBe(false));
  server.on(SESSION, lasting());
  const seen = everyState();
  await linkPasted();
  await screen.findByLabelText("New password");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await screen.findByText("Employees scored");
  await settle();
  expect(isCovered()).toBe(false);
  expect(seen().filter((s) => s.covered)).toEqual([]);
});

test("a page never covered: an account link's page and its Cancel cover nothing (the half-typed code's way)",
  async () => {
    const { user } = await signedIn();
    const seen = everyState();
    await linkPasted();
    await screen.findByLabelText("New password");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await screen.findByText("Employees scored");
    await settle();
    expect(isCovered()).toBe(false);
    expect(seen().filter((s) => s.covered)).toEqual([]);
  });
