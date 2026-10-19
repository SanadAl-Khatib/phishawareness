import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import Entrance from "./Entrance.jsx";
import { LOGIN, deferred, fakeServer, inMinutes } from "../test/server.js";

// a right password's answer: nobody is signed in - the code comes next (Phase 6b)
const STEP = { next: "code", expires_at: inMinutes(5), email: "op@example.test" };
const FORGOT = "POST /api/v1/account/forgot";
const FORGOT_ANSWER = "If that address has an account, an email with a reset link is on its way. "
  + "The link works for 1 hour.";

// A server that is set up: the entrance checks, then shows sign-in.
async function signInScreen(routes = {}) {
  const server = fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...routes });
  const onSession = vi.fn();
  render(<Entrance onSession={onSession} />);
  await screen.findByRole("heading", { name: "Sign in" });
  return { server, onSession, user: userEvent.setup() };
}

async function fillIn(user, email, password) {
  await user.type(screen.getByLabelText("Email"), email);
  await user.type(screen.getByLabelText("Password"), password);
}

describe("sign-in", () => {
  test("offers no demo organisation and no demo logins (audit L8)", async () => {
    await signInScreen();
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/demo/i);
    expect(screen.getByLabelText("Email").getAttribute("placeholder") || "").not.toMatch(/demo/i);
    expect(screen.getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Sign in", "Forgot password?"]);
    expect(screen.getByLabelText("Email")).toBeRequired();                 // FX13
    expect(screen.getByLabelText("Password")).toBeRequired();
  });

  test("a correct password signs nobody in yet: the second step comes next", async () => {
    const { server, onSession, user } = await signInScreen({ [LOGIN]: { body: STEP } });
    await fillIn(user, "  op@example.test ", "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
    expect(onSession).not.toHaveBeenCalled();
    const sent = server.sent(LOGIN)[0].form();
    expect(sent.get("username")).toBe("op@example.test");
    expect(sent.get("password")).toBe("correct horse battery");
  });

  test("an answer that is not a step is never taken for a sign-in", async () => {
    const { onSession, user } = await signInScreen({ [LOGIN]: { body: {
      role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null } } });
    await fillIn(user, "op@example.test", "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer properly (200) - try again in a moment.");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(onSession).not.toHaveBeenCalled();
  });

  test("a refused sign-in says why and lets the person try again", async () => {
    const { onSession, user } = await signInScreen({
      [LOGIN]: { status: 401, body: { detail: "incorrect email or password" } } });
    await fillIn(user, "op@example.test", "wrong one");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect email or password.");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    expect(onSession).not.toHaveBeenCalled();
  });

  test("too many attempts is not called a wrong password", async () => {
    const { user } = await signInScreen({
      [LOGIN]: { status: 429, body: { detail: "rate limit exceeded - try again shortly" } } });
    await fillIn(user, "op@example.test", "whatever it is");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rate limit exceeded - try again shortly");
  });

  test("while signing in, more clicks, Enter or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = await signInScreen({ [LOGIN]: () => held.promise });
    await fillIn(user, "op@example.test", "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const button = await screen.findByRole("button", { name: /Signing in/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    await user.type(screen.getByLabelText("Password"), "{Enter}");
    // a password manager submitting the form itself passes the disabled button
    act(() => { button.form.requestSubmit(); });
    held.resolve({ body: STEP });
    expect(await screen.findByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
    expect(server.sent(LOGIN)).toHaveLength(1);
  });
});

test("each new screen takes the focus to its heading (review FX8)", async () => {
  const { user } = await signInScreen();
  await user.click(screen.getByRole("button", { name: "Forgot password?" }));
  expect(screen.getByRole("heading", { name: "Forgot your password?" })).toHaveFocus();
  await user.click(screen.getByRole("button", { name: "Back to sign in" }));
  expect(screen.getByRole("heading", { name: "Sign in" })).toHaveFocus();
});

describe("forgot password", () => {
  test("takes the typed address along and shows the server's answer", async () => {
    const { server, user } = await signInScreen({ [FORGOT]: { status: 202, body: { message: FORGOT_ANSWER } } });
    await user.type(screen.getByLabelText("Email"), "op@example.test");
    await user.click(screen.getByRole("button", { name: "Forgot password?" }));
    expect(screen.getByRole("heading", { name: "Forgot your password?" })).toBeInTheDocument();
    const email = screen.getByLabelText("Email");
    expect(email).toHaveValue("op@example.test");
    await user.clear(email);
    await user.type(email, " someone@example.test ");
    const region = screen.getByRole("status");                           // there before the answer
    expect(region).toBeEmptyDOMElement();
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    await waitFor(() => expect(region).toHaveTextContent(FORGOT_ANSWER));
    expect(region).toHaveFocus();                                          // the form is gone (FX8)
    expect(server.sent(FORGOT)[0].json()).toEqual({ email: "someone@example.test" });
    expect(screen.queryByRole("button", { name: "Send reset link" })).toBeNull();
  });

  test("too many requests shows the server's sentence", async () => {
    const { user } = await signInScreen({
      [FORGOT]: { status: 429, body: { detail: "rate limit exceeded - try again shortly" } } });
    await user.click(screen.getByRole("button", { name: "Forgot password?" }));
    await user.type(screen.getByLabelText("Email"), "op@example.test");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rate limit exceeded - try again shortly");
    expect(screen.getByRole("button", { name: "Send reset link" })).toBeEnabled();
  });

  test("while sending, more clicks, Enter or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = await signInScreen({ [FORGOT]: () => held.promise });
    await user.click(screen.getByRole("button", { name: "Forgot password?" }));
    await user.type(screen.getByLabelText("Email"), "op@example.test");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    const button = await screen.findByRole("button", { name: /Sending/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    await user.type(screen.getByLabelText("Email"), "{Enter}");
    act(() => { button.form.requestSubmit(); });
    held.resolve({ status: 202, body: { message: FORGOT_ANSWER } });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(FORGOT_ANSWER));
    expect(server.sent(FORGOT)).toHaveLength(1);
  });

  test("back to sign-in keeps the address", async () => {
    const { user } = await signInScreen();
    await user.click(screen.getByRole("button", { name: "Forgot password?" }));
    await user.type(screen.getByLabelText("Email"), "op@example.test");
    await user.click(screen.getByRole("button", { name: "Back to sign in" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");
  });
});

test("a password answer that comes after \"Forgot password?\" was chosen changes nothing (review FX11)", async () => {
  const held = deferred();
  const { user } = await signInScreen({ [LOGIN]: () => held.promise });
  await fillIn(user, "op@example.test", "correct horse battery");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("button", { name: /Signing in/ });
  await user.click(screen.getByRole("button", { name: "Forgot password?" }));
  await act(async () => {
    held.resolve({ body: STEP });
    await new Promise((r) => setTimeout(r, 20));
  });
  expect(screen.getByRole("heading", { name: "Forgot your password?" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Enter your code" })).toBeNull();
});
