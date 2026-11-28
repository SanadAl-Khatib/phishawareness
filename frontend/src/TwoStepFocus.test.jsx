// Controls that remove themselves while they have the focus hand it on
// (Phase 6b review FX4 / A2 + R6; WCAG 2.4.3): both "Try again" buttons of
// two-step sign-in, and the two buttons of the note after a recovery-code
// sign-in. The focus goes to the heading of what the button was about, or to
// the control that leads there - never to the page body, where a keyboard or
// screen-reader user has lost their place.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import Entrance from "./components/Entrance.jsx";
import TwoStepPanel from "./components/TwoStepPanel.jsx";
import { CODE, LOGIN, accountBlock, deferred, fakeServer, inMinutes, signIn, signInSteps } from "./test/server.js";

const STATE = "GET /api/v1/auth/two-step";
const START = "POST /api/v1/auth/totp/start";
const NOT_NOW = { status: 500, body: { detail: "It could not be done - try again." } };
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const left = (n) => ({ body: { recovery_codes_left: n } });

describe("'Try again' hands the focus to the heading before it goes", () => {
  test("in the Account view's panel - whether the next try works or not", async () => {
    signIn({ email: "op@example.test", role: "operator" });
    fakeServer({ [STATE]: [NOT_NOW, NOT_NOW, left(4)] });
    const user = userEvent.setup();
    render(<TwoStepPanel email="op@example.test" />);
    const title = screen.getByRole("heading", { level: 2, name: "Two-step sign-in" });
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(title).toHaveFocus();
    await user.click(await screen.findByRole("button", { name: "Try again" }));     // it failed again
    expect(await screen.findByText("You have 4 recovery codes left.")).toBeInTheDocument();
    expect(title).toHaveFocus();
  });

  test("on the screen that sets two-step sign-in up", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } },
                 [LOGIN]: { body: { next: "set_up", expires_at: inMinutes(30), email: "op@example.test" } },
                 [START]: [NOT_NOW, { body: KEY }] });
    const user = userEvent.setup();
    render(<Entrance onSession={vi.fn()} />);
    await user.type(await screen.findByLabelText("Email"), "op@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    expect(await screen.findByText(KEY.secret)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Set up two-step sign-in" })).toHaveFocus();
  });
});

describe("the note after a sign-in with a recovery code", () => {
  const NEXT = { role: "operator", tenant_id: "t1", email: "next@example.test", department_scope: null };
  const dashboard = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
  const account = () => within(accountBlock()).getByRole("button", { name: "Account" });

  async function signedInWithARecoveryCode(routes = {}) {
    fakeServer({ ...dashboard, [STATE]: left(2), "GET /api/v1/setup/status": { body: { needed: false } },
                 ...signInSteps(NEXT), [CODE]: { body: { ...NEXT, recovery_codes_left: 2 } }, ...routes });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), NEXT.email);
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.type(await screen.findByLabelText("Code from your authenticator app"), "abcd-efgh-jklm-npqr");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText(/^You signed in with a recovery code\./, { selector: "[aria-live]" });
    return user;
  }

  test("'Open two-step sign-in' takes the focus to the Account view's heading", async () => {
    const user = await signedInWithARecoveryCode();
    await user.click(screen.getByRole("button", { name: "Open two-step sign-in" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Two-step sign-in" })).toHaveFocus();
  });

  test("'Dismiss' takes it to the Account button - where the note's subject lives", async () => {
    const user = await signedInWithARecoveryCode();
    await user.click(screen.getByRole("button", { name: "Dismiss the note about recovery codes" }));
    expect(account()).toHaveFocus();
  });

  // the whole app: a sign-in with a recovery code, the two-step panel, new recovery codes made with a code - 0.7 s alone, up to 4.1 s beside three whole suites (FX120b)
  test("the focus is moved once - a later change of the page does not take it back", async () => {
    const answer = deferred();
    const user = await signedInWithARecoveryCode({
      "POST /api/v1/auth/two-step/recovery-codes": () => answer.promise });
    await user.click(screen.getByRole("button", { name: "Open two-step sign-in" }));
    expect(await screen.findByRole("heading", { level: 2, name: "Two-step sign-in" })).toHaveFocus();
    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
    await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await user.click(screen.getByRole("button", { name: "Make new codes" }));     // the page is held: it renders again
    expect(screen.getByRole("button", { name: "Making..." })).toHaveFocus();
    answer.resolve({ body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } });
    expect(await screen.findByRole("heading", { name: "Save your new recovery codes" })).toHaveFocus();
  }, 20_000);

  // a deliberate move to a view puts the focus on the view's name (Phase 8, S7; N706) - it was left on the button
  test("opening the Account view from the account group puts the focus on the view's name", async () => {
    const user = await signedInWithARecoveryCode();
    await user.click(account());
    await screen.findByRole("heading", { level: 2, name: "Two-step sign-in" });
    expect(screen.getByRole("heading", { level: 1, name: "Account" })).toHaveFocus();
  });
});
