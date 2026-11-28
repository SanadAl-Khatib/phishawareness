// The console's Account view (Phase 6b): every signed-in person reaches
// their own two-step sign-in from the header - and someone who had to sign in
// with a recovery code is told how many they have left.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { CODE, accountBlock, fakeServer, inMinutes, signIn, signInSteps } from "./test/server.js";

const TWO_STEP = "GET /api/v1/auth/two-step";
const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));
const LEFT = { body: { recovery_codes_left: 7 } };
const NUDGE = "Make new ones - without one, a lost phone locks you out until an administrator resets your "
  + "two-step sign-in.";

function consoleFor(profile, routes = {}) {
  signIn(profile);
  const server = fakeServer({ ...dashboard("t1"), [TWO_STEP]: LEFT, ...routes });
  render(<App />);
  return { server, user: userEvent.setup() };
}
const account = () => within(accountBlock()).getByRole("button", { name: "Account" });

describe("the Account view", () => {
  // the whole app: the Account view and its two-step panel read, then back to Overview - 0.7 s alone, up to 3.2 s beside three whole suites (FX120b)
  test("opens from the header with the person's own two-step sign-in, and a tab leads back", async () => {
    const { server, user } = consoleFor({ role: "operator", tenant_id: "t1" });
    expect(account()).not.toHaveAttribute("aria-current");
    await user.click(account());
    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    expect(await screen.findByText("You have 7 recovery codes left.")).toBeInTheDocument();
    expect(account()).toHaveAttribute("aria-current", "page");
    expect(account()).toHaveClass("active");
    expect(screen.getByRole("button", { name: "Overview" })).not.toHaveClass("active");   // no tab is the page now
    expect(server.sent(TWO_STEP)).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Overview" }));
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
    expect(screen.getByRole("button", { name: "Overview" })).toHaveClass("active");
    expect(account()).not.toHaveAttribute("aria-current");
    expect(account()).not.toHaveClass("active");
  }, 20_000);

  test.each([["org_admin"], ["dept_viewer"]])("is there for every role (%s)", async (role) => {
    const { user } = consoleFor({ role, tenant_id: "t1", department_scope: role === "dept_viewer" ? "Finance" : null });
    await user.click(account());
    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
  });

  test("a super administrator reaches it without an organisation open - and gets back to the list", async () => {
    const orgs = [{ id: "o1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }];
    signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
    fakeServer({ "GET /api/v1/organisations": { body: orgs }, [TWO_STEP]: LEFT });
    render(<App />);
    const user = userEvent.setup();
    expect(await screen.findByRole("rowheader", { name: "Contoso" })).toBeInTheDocument();
    await user.click(account());
    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    expect(screen.queryByRole("rowheader", { name: "Contoso" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Organisations" }));
    expect(await screen.findByRole("rowheader", { name: "Contoso" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
  });

  test("the next account does not start on it", async () => {
    const { user } = consoleFor({ role: "operator", tenant_id: "t1" }, {
      "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
      "GET /api/v1/setup/status": { body: { needed: false } },
      ...signInSteps({ role: "operator", tenant_id: "t1", email: "next@example.test", department_scope: null }) });
    await user.click(account());
    await screen.findByRole("heading", { name: "Two-step sign-in" });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await signInWith(user, "123456");
    await waitFor(() => expect(screen.getByRole("button", { name: "Overview" })).toHaveClass("active"));
    expect(screen.queryByRole("heading", { name: "Two-step sign-in" })).toBeNull();
  });
});

// At the password form: the password, then `code` at the code step.
async function signInWith(user, code) {
  await user.type(await screen.findByLabelText("Email"), "next@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await user.type(await screen.findByLabelText("Code from your authenticator app"), code);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("after signing in with a recovery code", () => {
  const NEXT = { role: "operator", tenant_id: "t1", email: "next@example.test", department_scope: null };
  // a console on the sign-in form, whose next sign-in answers `left` recovery codes left
  async function signedInWith(left) {
    const server = fakeServer({ ...dashboard("t1"), [TWO_STEP]: LEFT,
      "GET /api/v1/setup/status": { body: { needed: false } },
      "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
      ...signInSteps(NEXT), [CODE]: [{ body: { ...NEXT, recovery_codes_left: left } }, { body: NEXT }] });
    render(<App />);
    const user = userEvent.setup();
    await signInWith(user, "abcd-efgh-jklm-npqr");
    await screen.findByRole("button", { name: "Overview" });
    return { server, user };
  }
  const NOTE = /^You signed in with a recovery code\./;

  test.each([
    [7, "You signed in with a recovery code. You have 7 recovery codes left."],
    [1, `You signed in with a recovery code. You have 1 recovery code left. ${NUDGE}`],
    [0, `You signed in with a recovery code. You have no recovery codes left. ${NUDGE}`],
  ])("the console says how many are left (%i)", async (left, said) => {
    await signedInWith(left);
    // told once by its region (J2, N906), and seen as before - a copy hidden from screen readers
    expect(await screen.findByText(said, { selector: "[aria-live]" })).toHaveAttribute("aria-live", "polite");
    expect(screen.getByText(said, { selector: "[aria-hidden='true']" })).toBeInTheDocument();
    expect(getStoredProfile()).toEqual(NEXT);              // what is said once is not kept
  });

  test("its button opens the Account view, and the note has done its work", async () => {
    const { user } = await signedInWith(2);
    await screen.findByText(NOTE, { selector: "[aria-live]" });
    await user.click(screen.getByRole("button", { name: "Open two-step sign-in" }));
    expect(await screen.findByRole("heading", { name: "Two-step sign-in" })).toBeInTheDocument();
    expect(screen.queryAllByText(NOTE)).toEqual([]);
    expect(screen.queryByRole("button", { name: "Open two-step sign-in" })).toBeNull();
  });

  test("it can be dismissed", async () => {
    const { user } = await signedInWith(2);
    await screen.findByText(NOTE, { selector: "[aria-live]" });
    await user.click(screen.getByRole("button", { name: "Dismiss the note about recovery codes" }));
    expect(screen.queryAllByText(NOTE)).toEqual([]);
    expect(screen.queryByRole("button", { name: "Open two-step sign-in" })).toBeNull();
    expect(screen.getByRole("button", { name: "Overview" })).toHaveClass("active");
  });

  // the whole app: a sign-in with a recovery code, a sign-out, a sign-in with the app's code - 0.6 s alone, up to 3.1 s beside three whole suites (FX120b)
  test("it is not said again to the next sign-in, made with the authenticator's code", async () => {
    const { user } = await signedInWith(2);
    await screen.findByText(NOTE, { selector: "[aria-live]" });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await signInWith(user, "123456");
    await screen.findByRole("button", { name: "Overview" });
    expect(screen.queryAllByText(NOTE)).toEqual([]);
  }, 20_000);

  test("a first sign-in that set two-step sign-in up says nothing either", async () => {
    fakeServer({ ...dashboard("t1"), "GET /api/v1/setup/status": { body: { needed: false } },
                 "POST /api/v1/auth/login": { body: { next: "set_up", expires_at: "2099-01-01T00:00:00Z",
                                                      email: "next@example.test" } },
                 "POST /api/v1/auth/totp/start": { body: { secret: "JBSW Y3DP", uri: "otpauth://totp/x", qr: ["1"] } },
                 "POST /api/v1/auth/totp/confirm": { body: { ...NEXT, recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } },
                 // the browser's session is the new account's (the codes screen asks before it opens - final F1)
                 "GET /api/v1/auth/session": () => ({ body: { ...NEXT, signed_in_until: inMinutes(480),
                                                              idle_until: inMinutes(30), now: inMinutes(0) } }) });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "next@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await user.click(await screen.findByRole("button", { name: "I have saved them" }));
    await screen.findByRole("button", { name: "Overview" });
    expect(getStoredProfile()).toEqual(NEXT);
    expect(screen.queryAllByText(NOTE)).toEqual([]);
    expect(screen.queryByRole("button", { name: "Open two-step sign-in" })).toBeNull();
  });

  test("a sign-in with the authenticator's code says nothing", async () => {
    fakeServer({ ...dashboard("t1"), "GET /api/v1/setup/status": { body: { needed: false } },
                 ...signInSteps({ ...NEXT, recovery_codes_left: null }) });
    render(<App />);
    await signInWith(userEvent.setup(), "123456");
    await screen.findByRole("button", { name: "Overview" });
    expect(screen.queryAllByText(NOTE)).toEqual([]);
    expect(screen.queryByRole("button", { name: "Open two-step sign-in" })).toBeNull();
  });
});

function getStoredProfile() {
  return JSON.parse(localStorage.getItem("phish_session"));
}
