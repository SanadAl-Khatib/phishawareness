import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import Entrance from "./Entrance.jsx";
import { deferred, fakeServer, noticeTold, screenTold } from "../test/server.js";

const STATUS = "GET /api/v1/setup/status";
const SETUP = "POST /api/v1/setup";
const CODE = "k7mp-2qrs x9tv-WX3Y";                    // typed loosely: the server tidies it
const STARTED = { status: 202, body: { sent_to: "owner@example.test", expires_hours: 24, outbox: false } };

function arrive(routes) {
  const server = fakeServer({ [STATUS]: { body: { needed: true } }, ...routes });
  render(<Entrance onSession={vi.fn()} />);
  return { server, user: userEvent.setup() };
}

async function submitSetup(user) {
  await screen.findByRole("heading", { name: "Set up PhishAwareness" });
  await user.type(screen.getByLabelText("Setup code"), CODE);
  await user.type(screen.getByLabelText("Super administrator's email"), "owner@example.test");
  await user.click(screen.getByRole("button", { name: "Send the setup link" }));
}

describe("first visit", () => {
  test("a server without an administrator shows the setup screen", async () => {
    const { server } = arrive();
    expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toBeInTheDocument();
    expect(screen.getByText(/printed in the server console/)).toBeInTheDocument();
    expect(screen.getByLabelText("Setup code")).toBeRequired();            // FX13
    expect(screen.getByLabelText("Super administrator's email")).toBeRequired();
    expect(server.sent(STATUS)).toHaveLength(1);
  });

  test("a server that is set up shows sign-in", async () => {
    arrive({ [STATUS]: { body: { needed: false } } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("when the check itself fails, it says why and can be tried again (review FX7)", async () => {
    const { server } = arrive({ [STATUS]: [
      { status: 429, body: { detail: "rate limit exceeded - try again shortly" } }, { body: { needed: true } }] });
    expect(await screen.findByRole("alert")).toHaveTextContent("rate limit exceeded - try again shortly");
    expect(screen.queryByLabelText("Password")).toBeNull();          // not a silent sign-in
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toBeInTheDocument();
    expect(server.sent(STATUS)).toHaveLength(2);
  });

  test("Try again keeps the focus on the screen while it asks (re-review RL3)", async () => {
    const held = deferred();
    arrive({ [STATUS]: [{ status: 429, body: { detail: "rate limit exceeded - try again shortly" } },
                        () => held.promise] });
    await userEvent.setup().click(await screen.findByRole("button", { name: "Try again" }));
    expect(screen.getByRole("heading", { name: "Checking the server" })).toHaveFocus();
    held.resolve({ body: { needed: true } });
    expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toHaveFocus();
  });

  test("...or the visitor can go on to sign in", async () => {
    arrive({ [STATUS]: { status: 502, body: "Bad Gateway" } });
    await userEvent.setup().click(await screen.findByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("during a recovery an existing account can still sign in", async () => {
    const { user } = arrive();
    await screen.findByRole("heading", { name: "Set up PhishAwareness" });
    await user.click(screen.getByRole("button", { name: "Sign in instead" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("the setup screen", () => {
  test("code + address: the link is on its way, and for how long", async () => {
    const { server, user } = arrive({ [SETUP]: STARTED });
    await submitSetup(user);
    await screenTold(
      "We sent a link to owner@example.test. Open it to choose the super administrator's password - it works for 24 hours.");
    expect(server.sent(SETUP)[0].json()).toEqual({ code: CODE, email: "owner@example.test" });
    expect(screen.queryByText(/development server/)).toBeNull();
    expect(screen.getByRole("heading", { name: "Check your email" })).toHaveFocus();   // FX8
  });

  // chat 75, H-2: a link stood here that could never open - the viewer refuses a click from another page, and is off
  // unless it is switched on
  test("a recovery link works for 1 hour, and a development server says where the email is", async () => {
    const { user } = arrive({ [SETUP]: { status: 202, body: {
      sent_to: "owner@example.test", expires_hours: 1, outbox: true } } });
    await submitSetup(user);
    await screenTold("it works for 1 hour.");
    expect(screen.getByText(/This is a development server/)).toHaveTextContent("This is a development server: the email "
      + "was saved as a file, not sent. The server console names the file. Open it in a text editor, copy the link and "
      + "paste it into the address bar.");
    expect(screen.queryByRole("link")).toBeNull();
  });

  test.each([
    [403, "That code is not right - check the server console."],
    [409, "No setup code is open - restart the server to print a new one on its console."],
    [409, "That address already has an account."],
    [422, "Enter a valid email address."],
    [429, "rate limit exceeded - try again shortly"],
    [502, "The setup email could not be sent: the mail server did not accept it (the server log has its reply). Nothing was kept."],
    [503, "The setup email could not be sent: this server cannot send email yet (SMTP_HOST is not set). Nothing was kept."],
  ])("a %i refusal is shown as the server words it, and the form stays", async (status, detail) => {
    const { user } = arrive({ [SETUP]: { status, body: { detail } } });
    await submitSetup(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(detail);
    expect(screen.getByLabelText("Setup code")).toHaveValue(CODE);
    expect(screen.getByRole("button", { name: "Send the setup link" })).toBeEnabled();
  });

  test("setup that was finished meanwhile (404) goes to sign-in and says so", async () => {
    const { user } = arrive({ [SETUP]: { status: 404, body: { detail: "Not Found" } } });
    await submitSetup(user);
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await noticeTold("Setup is already complete - sign in.");
  });

  test("a typo in the address can be corrected - the code stays", async () => {
    const { server, user } = arrive({ [SETUP]: STARTED });
    await submitSetup(user);
    await screenTold("We sent a link to");
    await user.click(screen.getByRole("button", { name: "Use a different address" }));
    expect(screen.getByLabelText("Setup code")).toHaveValue(CODE);
    expect(screen.getByLabelText("Super administrator's email")).toHaveValue("owner@example.test");
    expect(server.sent(SETUP)).toHaveLength(1);
  });

  test("while sending, more clicks or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = arrive({ [SETUP]: () => held.promise });
    await submitSetup(user);
    const button = await screen.findByRole("button", { name: /Sending/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    act(() => { button.form.requestSubmit(); });
    held.resolve(STARTED);
    await screenTold("We sent a link to");
    await waitFor(() => expect(server.sent(SETUP)).toHaveLength(1));
  });
});
