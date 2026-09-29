import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { getSession } from "../api.js";
import { deferred, fakeServer, signIn } from "../test/server.js";

const TOKEN = "Abc_def-0123456789abcdefghijklmnopqrstuvwxy";
const INSPECT = "POST /api/v1/account/link/inspect";
const COMPLETE = "POST /api/v1/account/link/complete";
const STATUS = "GET /api/v1/setup/status";
const LOGOUT = "POST /api/v1/auth/logout";
const GOOD = "violet-harbor-ceramic-47";
const UNUSABLE = "This link is not valid any more - it may have expired or already been used. Ask for a new one.";
const INVITE = { purpose: "invite", email: "new.person@example.test", organisation: "Northwind Traders",
                 expires_at: "2026-10-01T09:30:00Z" };
const DONE = { body: { email: INVITE.email, purpose: "invite" } };

function openLink(routes, token = TOKEN) {
  const server = fakeServer({ [INSPECT]: { body: INVITE }, ...routes });
  render(<App initialLink={token} />);
  return { server, user: userEvent.setup() };
}

async function choose(user, password, repeat = password) {
  await user.type(await screen.findByLabelText("New password"), password);
  await user.type(screen.getByLabelText("Repeat the password"), repeat);
  await user.click(screen.getByRole("button", { name: "Set password" }));
}

describe("the account link page", () => {
  test.each([
    ["invite", "Accept your invitation", "new.person@example.test is invited to Northwind Traders."],
    ["setup", "Finish setting up", "the super administrator"],
    ["reset", "Choose a new password", "Choose a new password for new.person@example.test."],
  ])("a %s link says what it is for", async (purpose, heading, words) => {
    const { server } = openLink({ [INSPECT]: { body: { ...INVITE, purpose } } });
    expect(await screen.findByRole("heading", { name: heading })).toBeInTheDocument();
    expect(document.body.textContent).toContain(words);
    expect(screen.getByLabelText("Email")).toHaveValue(INVITE.email);
    expect(server.sent(INSPECT)[0].json()).toEqual({ token: TOKEN });
  });

  test("tells what a password needs before one is typed", async () => {
    openLink();
    await screen.findByLabelText("New password");
    for (const hint of ["At least 12 characters", "Not a common or leaked password",
                        "Not your name, email address or organisation", "No runs like 1234"]) {
      expect(screen.getByText(new RegExp(hint))).toBeInTheDocument();
    }
  });

  test("a good password -> sign-in with the address filled in (Gate 1 Q2)", async () => {
    const { server, user } = openLink({ [COMPLETE]: DONE });
    await choose(user, GOOD);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue(INVITE.email);
    expect(screen.getByRole("status")).toHaveTextContent("Your password is set - sign in with it.");
    expect(server.sent(COMPLETE)[0].json()).toEqual({ token: TOKEN, password: GOOD });
    expect(server.sent(STATUS)).toHaveLength(0);         // straight to sign-in
    expect(screen.getByRole("heading", { name: "Sign in" })).toHaveFocus();   // FX8
  });

  test("every problem with the password is listed, in the server's order", async () => {
    const problems = ["Use at least 12 characters.", "Do not use your name or email address.",
                      "This password is on a list of leaked passwords."];
    const { user } = openLink({ [COMPLETE]: { status: 422, body: { detail: { password: problems } } } });
    await choose(user, "newperson1");
    const alert = await screen.findByRole("alert");
    await waitFor(() => expect(alert.querySelectorAll("li")).toHaveLength(3));
    expect([...alert.querySelectorAll("li")].map((li) => li.textContent)).toEqual(problems);
    expect(screen.getByLabelText("New password")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("New password")).toHaveValue("newperson1");
    await user.type(screen.getByLabelText("Repeat the password"), "x");      // now they differ
    await user.click(screen.getByRole("button", { name: "Set password" }));
    await waitFor(() => expect(alert.querySelectorAll("li")).toHaveLength(0));
    expect(alert).toHaveTextContent("The two passwords are not the same.");
  });

  test("two different passwords are caught before anything is sent", async () => {
    const { server, user } = openLink();
    await choose(user, GOOD, `${GOOD}x`);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The two passwords are not the same.");
    expect(server.sent(COMPLETE)).toHaveLength(0);
    const repeat = screen.getByLabelText("Repeat the password");               // FX13
    expect(repeat).toBeRequired();
    expect(repeat).toHaveAttribute("aria-invalid", "true");
    expect(repeat).toHaveAccessibleDescription("The two passwords are not the same.");
    await user.type(repeat, "y");                                     // typing clears it...
    expect(alert).toBeEmptyDOMElement();
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(alert).toHaveTextContent("The two passwords are not the same.");   // ...so it is said again
  });

  test("an unusable link says so and leads to sign-in", async () => {
    const { user } = openLink({ [INSPECT]: { status: 400, body: { detail: UNUSABLE } },
                                [STATUS]: { body: { needed: false } } });
    expect(await screen.findByRole("heading", { name: "This link cannot be used" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(UNUSABLE);
    expect(screen.queryByLabelText("New password")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Go to sign in" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("a link used up meanwhile (400 on completing) says so", async () => {
    const { user } = openLink({ [COMPLETE]: { status: 400, body: { detail: UNUSABLE } } });
    await choose(user, GOOD);
    expect(await screen.findByRole("heading", { name: "This link cannot be used" })).toBeInTheDocument();
  });

  test("a damaged link is refused without asking the server", async () => {
    const { server } = openLink({}, "");
    expect(await screen.findByRole("heading", { name: "This link cannot be used" })).toBeInTheDocument();
    expect(server.requests).toHaveLength(0);
  });

  test("the password check being unavailable (503) is said, and the form stays", async () => {
    const detail = "The password check is unavailable right now, so no password can be set - the server log says why.";
    const { user } = openLink({ [COMPLETE]: { status: 503, body: { detail } } });
    await choose(user, GOOD);
    expect(await screen.findByRole("alert")).toHaveTextContent(detail);
    expect(screen.getByRole("button", { name: "Set password" })).toBeEnabled();
  });

  test("when the link cannot be checked (no connection), it can be tried again", async () => {
    const { server, user } = openLink({ [INSPECT]: [
      () => { throw new TypeError("Failed to fetch"); }, { body: INVITE }] });
    expect(await screen.findByRole("alert"))
      .toHaveTextContent("The server cannot be reached - check the connection and try again.");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
    expect(server.sent(INSPECT)).toHaveLength(2);
  });

  test("while saving, more clicks or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = openLink({ [COMPLETE]: () => held.promise });
    await choose(user, GOOD);
    const button = await screen.findByRole("button", { name: /Saving/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    act(() => { button.form.requestSubmit(); });
    held.resolve(DONE);
    await screen.findByRole("heading", { name: "Sign in" });
    expect(server.sent(COMPLETE)).toHaveLength(1);
  });
});

test("a link pasted into a tab where the console is already open is taken too", async () => {
  // only the #fragment changes: the page does not reload, main.jsx does not run again
  const server = fakeServer({ [STATUS]: { body: { needed: false } }, [INSPECT]: { body: INVITE } });
  render(<App />);
  await screen.findByRole("heading", { name: "Sign in" });
  act(() => { window.location.hash = `#link=${TOKEN}`; });
  expect(await screen.findByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
  expect(window.location.hash).toBe("");
  expect(server.sent(INSPECT)[0].json()).toEqual({ token: TOKEN });
});

test("a damaged link pasted the same way is refused too", async () => {
  fakeServer({ [STATUS]: { body: { needed: false } } });
  render(<App />);
  await screen.findByRole("heading", { name: "Sign in" });
  act(() => { window.location.hash = "#link=not a token"; });
  expect(await screen.findByRole("heading", { name: "This link cannot be used" })).toBeInTheDocument();
  expect(window.location.hash).toBe("");
});

test("Try again keeps the focus on the link page (re-review RL3)", async () => {
  const held = deferred();
  const { user } = openLink({ [INSPECT]: [() => { throw new TypeError("Failed to fetch"); }, () => held.promise] });
  expect(await screen.findByRole("heading", { name: "Could not check your link" })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(screen.getByRole("heading", { name: "Checking your link" })).toHaveFocus();
  held.resolve({ body: INVITE });
  expect(await screen.findByRole("heading", { name: "Accept your invitation" })).toHaveFocus();
});

describe("another link pasted while a link page is open (review FX1)", () => {
  const TOKEN_B = "Bbb_bbb-0123456789abcdefghijklmnopqrstuvwxy";
  const BOB = { ...INVITE, purpose: "reset", email: "bob@example.test" };
  const byToken = (b) => (request) => (request.json().token === TOKEN_B ? b : { body: INVITE });

  test("a good link pasted over an unusable one is checked afresh", async () => {
    fakeServer({ [INSPECT]: { body: INVITE } });
    render(<App initialLink="" />);
    await screen.findByRole("heading", { name: "This link cannot be used" });
    act(() => { window.location.hash = `#link=${TOKEN}`; });
    expect(await screen.findByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
  });

  test("the new link starts clean: nothing typed for the first one is kept or sent with it", async () => {
    const held = deferred();
    const server = fakeServer({ [INSPECT]: byToken(held.promise), [COMPLETE]: { body: { email: BOB.email, purpose: "reset" } } });
    render(<App initialLink={TOKEN} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New password"), "typed for new.person");
    act(() => { window.location.hash = `#link=${TOKEN_B}`; });
    expect(await screen.findByRole("heading", { name: "Checking your link" })).toBeInTheDocument();
    expect(screen.queryByLabelText("New password")).toBeNull();          // not the old form
    held.resolve({ body: BOB });
    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue(BOB.email);
    expect(screen.getByLabelText("New password")).toHaveValue("");
    await choose(user, GOOD);
    await screen.findByRole("heading", { name: "Sign in" });
    expect(server.sent(COMPLETE)[0].json()).toEqual({ token: TOKEN_B, password: GOOD });
  });

  test("the first link's answer arriving after the second link came is ignored", async () => {
    const held = deferred();
    fakeServer({ [INSPECT]: byToken({ body: BOB }), [COMPLETE]: () => held.promise });
    render(<App initialLink={TOKEN} />);
    const user = userEvent.setup();
    await choose(user, GOOD);                                            // A's save is on its way
    act(() => { window.location.hash = `#link=${TOKEN_B}`; });
    await screen.findByRole("heading", { name: "Choose a new password" });
    held.resolve(DONE);                                                  // A's answer, too late
    await act(async () => { await held.promise; });
    expect(screen.getByRole("heading", { name: "Choose a new password" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sign in" })).toBeNull();
  });

  test("a new link clears the note left by the previous one", async () => {
    fakeServer({ [INSPECT]: byToken({ body: BOB }), [COMPLETE]: DONE,
                 [STATUS]: { body: { needed: false } } });
    render(<App initialLink={TOKEN} />);
    const user = userEvent.setup();
    await choose(user, GOOD);
    expect(await screen.findByRole("status")).toHaveTextContent("Your password is set");
    act(() => { window.location.hash = `#link=${TOKEN_B}`; });
    await screen.findByRole("heading", { name: "Choose a new password" });
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText("Your password is set - sign in with it.")).toBeNull();
  });
});

describe("a link opened while someone is signed in", () => {
  test("while saving, Cancel does nothing - the used link still ends the earlier session (re-review RM3)", async () => {
    signIn({ email: "someone.else@example.test" });
    const held = deferred();
    const { server, user } = openLink({ [COMPLETE]: () => held.promise,
                                        [LOGOUT]: { body: { status: "logged_out" } } });
    await choose(user, GOOD);
    const cancel = screen.getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveAttribute("aria-disabled", "true");
    await user.click(cancel);
    expect(screen.getByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
    held.resolve(DONE);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(server.sent(LOGOUT)).toHaveLength(1);
    expect(getSession()).toBeNull();
  });

  test("a second link pasted while the earlier session signs out keeps its own page (re-review RM3)", async () => {
    const TOKEN_B = "Bbb_bbb-0123456789abcdefghijklmnopqrstuvwxy";
    const BOB = { ...INVITE, purpose: "reset", email: "bob@example.test" };
    signIn({ email: "someone.else@example.test" });
    const out = deferred();
    fakeServer({ [INSPECT]: (r) => (r.json().token === TOKEN_B ? { body: BOB } : { body: INVITE }),
                 [COMPLETE]: DONE, [LOGOUT]: () => out.promise });
    render(<App initialLink={TOKEN} />);
    const user = userEvent.setup();
    await choose(user, GOOD);
    expect(await screen.findByRole("heading", { name: "Signing out" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel" })).toBeNull();     // nothing to cancel now
    act(() => { window.location.hash = `#link=${TOKEN_B}`; });
    await waitFor(() => expect(window.location.hash).toBe(""));        // the new link is taken...
    out.resolve({ body: { status: "logged_out" } });                    // ...before the sign-out ends
    expect(await screen.findByRole("heading", { name: "Choose a new password" })).toBeInTheDocument();
    expect(screen.queryByText("Your password is set - sign in with it.")).toBeNull();
  });

  const DASHBOARD = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

  test("the link wins; once used, the earlier session is signed out", async () => {
    signIn({ email: "someone.else@example.test" });
    const { server, user } = openLink({ [COMPLETE]: DONE, [LOGOUT]: { body: { status: "logged_out" } } });
    await choose(user, GOOD);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue(INVITE.email);
    await waitFor(() => expect(server.sent(LOGOUT)).toHaveLength(1));
    expect(getSession()).toBeNull();
  });

  test("after signing in and out again, the 'password is set' note is gone", async () => {
    const LOGIN = "POST /api/v1/auth/login";
    const { server, user } = openLink({
      [COMPLETE]: DONE, ...DASHBOARD, [LOGOUT]: { body: { status: "logged_out" } },
      [LOGIN]: { body: { access_token: "jwt", token_type: "bearer", role: "operator", tenant_id: "t1",
                         email: INVITE.email, department_scope: null } },
      [STATUS]: { body: { needed: false } } });
    await choose(user, GOOD);
    await user.type(await screen.findByLabelText("Password"), GOOD);
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByText("Your password is set - sign in with it.")).toBeNull();
    expect(server.sent(STATUS)).toHaveLength(1);        // a fresh arrival checks again
  });

  test("cancelling goes back to the console, still signed in", async () => {
    signIn({ email: "someone.else@example.test" });
    const { user } = openLink(DASHBOARD);
    await screen.findByLabelText("New password");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByText("someone.else@example.test")).toBeInTheDocument();
    expect(getSession()?.email).toBe("someone.else@example.test");
  });
});
