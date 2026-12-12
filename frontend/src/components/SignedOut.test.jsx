import process from "node:process";
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, screenTold, signIn, signInSteps, typeCode } from "../test/server.js";
import SignedOut from "./SignedOut.jsx";

// A session the server ended (Phase 6a-1): the console's next request hears a
// 401 {detail, code[, where]} and shows a signed-out screen saying why - with
// sign-in one action away and the address kept.
const SAID = {
  signed_out: "You are signed out. Sign in to continue.",
  idle: "You were signed out after 30 minutes without activity. Sign in again.",
  expired: "You were signed out because a sign-in lasts at most 8 hours. Sign in again.",
  password_changed: "You were signed out because this account's password was changed.",
  access_changed: "You were signed out because this account's access was changed.",
  removed: "You were signed out because this account was disabled or removed.",
  // Phase 7a (N18, N19)
  different_browser: "You were signed out because this sign-in was used from another browser. If that wasn't you, "
                     + "sign in again and " + "go to Security. In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.",
  reported: "You were signed out because this account's owner said a sign-in wasn't them. Check your email for "
            + "the link to choose a new password.",
  ended_by_owner: "You were signed out because this sign-in was ended from the account's Security page.",
  network_code_failed: "You were signed out because wrong codes were typed for this sign-in from a network it had "
                       + "not used. If that wasn't you, sign in again and " + "go to Security. In the console, open Account in the side menu (on a phone: Menu, then Account). Security is on that page.",
};
const ELSEWHERE = "You were signed out because this account signed in somewhere else. "
                  + "If that wasn't you, reset your password.";
const TITLES = {
  signed_out: "You are signed out",
  idle: "Signed out after inactivity",
  expired: "Your sign-in has ended",
  password_changed: "Your password was changed",
  access_changed: "Your access was changed",
  removed: "Account disabled or removed",
  different_browser: "Used from another browser",
  reported: "You said a sign-in wasn't you",
  ended_by_owner: "Sign-in ended",
  network_code_failed: "Too many wrong codes",
};
const never = () => new Promise(() => {});

// The overview's first request is refused with `answer`; the rest never answer.
function endedBy(answer) {
  return fakeServer({
    "GET /api/v1/tenants/t1/dashboard/summary": [answer, never],
    "GET /api/v1/tenants/t1/dashboard/departments": never,
    "GET /api/v1/tenants/t1/dashboard/campaigns": never,
    "GET /api/v1/tenants/t1/dashboard/trend": never,
    "GET /api/v1/setup/status": { body: { needed: false } },
    "POST /api/v1/account/forgot": { body: { message: "If it has an account, a link is on its way." } },
  });
}

describe("each reason has its own screen", () => {
  test.each(Object.keys(SAID))("%s", async (code) => {
    signIn({ email: "ana@example.test" });
    endedBy({ status: 401, body: { detail: SAID[code], code } });
    render(<App />);
    const heading = await screen.findByRole("heading", { name: TITLES[code] });
    await waitFor(() => expect(heading).toHaveFocus());
    await screenTold(SAID[code]);
    expect(screen.getByRole("button", { name: "Sign in again" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reset your password" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();      // the console is gone
  });

  test("the screen itself shows a reason it does not know as signed out", async () => {
    render(<SignedOut reason={{ code: "brand_new", detail: "", where: null }} onSignIn={() => {}} onForgot={() => {}} />);
    expect(screen.getByRole("heading", { name: "You are signed out" })).toBeInTheDocument();
    await screenTold(SAID.signed_out);
  });

  test.each(["different_browser", "reported", "ended_by_owner", "network_code_failed"])(
    "without the server's sentence, %s is said in the console's own copy of it", async (code) => {
      render(<SignedOut reason={{ code, detail: "", where: null }} onSignIn={() => {}} onForgot={() => {}} />);
      expect(screen.getByRole("heading", { name: TITLES[code] })).toBeInTheDocument();
      await screenTold(SAID[code]);
    });

  test("a 401 the console cannot read still says you are signed out, in its own words", async () => {
    signIn({});
    endedBy({ status: 401, body: { detail: "Not authenticated" } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "You are signed out" })).toBeInTheDocument();
    await screenTold(SAID.signed_out);
    expect(screen.queryByText("Not authenticated")).toBeNull();
  });
});

describe("signed in somewhere else", () => {
  const before = process.env.TZ;
  beforeEach(() => { process.env.TZ = "Asia/Tokyo"; });
  afterEach(() => { process.env.TZ = before; });
  const WHERE = { at: "2026-10-08T21:05:00+00:00", browser: "Firefox on Windows", network: "203.0.113.0/24" };

  test("says when (in local time), from which browser and which network", async () => {
    signIn({});
    endedBy({ status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere", where: WHERE } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Signed in somewhere else" })).toBeInTheDocument();
    const status = document.getElementById("signed-out-text");
    await waitFor(() => expect(status).toHaveTextContent("This account signed in again at"));
    // 21:05 UTC is 06:05 on the 9th in Tokyo - as the viewer's language writes it (review FX96: "6:05" held only
    // where times are written so); the time in 24 hours (N1138); a space is read as any space
    const inZone = (timeZone) => new RegExp(new Intl.DateTimeFormat(undefined, { dateStyle: "medium",
      timeStyle: "short", hourCycle: "h23", timeZone }).format(new Date(WHERE.at))
      .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
      .replace(/\s+/g, "\\s+"));
    expect(status).toHaveTextContent(inZone("Asia/Tokyo"));
    expect(status).not.toHaveTextContent(inZone("UTC"));
    expect(status).toHaveTextContent("from Firefox on Windows (network 203.0.113.0/24), so it was signed out here.");
    expect(status).toHaveTextContent("If that wasn't you, reset your password.");
  });

  test("without a record of the newer sign-in it says only that much", async () => {
    signIn({});
    endedBy({ status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere" } });
    render(<App />);
    const status = (await screenTold("signed out here")) && document.getElementById("signed-out-text");
    await waitFor(() => expect(status).toHaveTextContent(
      "This account signed in somewhere else, so it was signed out here. If that wasn't you, reset your password."));
    expect(status).not.toHaveTextContent("network");
  });

  test("an unknown browser and network are not made up", async () => {
    signIn({});
    endedBy({ status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere",
                                    where: { at: WHERE.at, browser: null, network: null } } });
    render(<App />);
    const status = (await screenTold("signed out here")) && document.getElementById("signed-out-text");
    await waitFor(() => expect(status).toHaveTextContent("from another browser, so it was signed out here."));
    expect(status).not.toHaveTextContent("network");
  });

  test("'Reset your password' goes to the reset form with the address filled", async () => {
    signIn({ email: "ana@example.test" });
    const server = endedBy({ status: 401, body: { detail: ELSEWHERE, code: "signed_in_elsewhere", where: WHERE } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Reset your password" }));
    expect(await screen.findByRole("heading", { name: "Forgot your password?" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("ana@example.test");
    await user.click(screen.getByRole("button", { name: "Send reset link" }));
    await waitFor(() => expect(server.sent("POST /api/v1/account/forgot")).toHaveLength(1));
    expect(server.sent("POST /api/v1/account/forgot")[0].json()).toEqual({ email: "ana@example.test" });
  });
});

test("'Sign in again' asks the server as a first visit does, then signs in with the address kept", async () => {
  signIn({ email: "ana@example.test" });
  const server = endedBy({ status: 401, body: { detail: SAID.idle, code: "idle" } });
  render(<App />);
  await userEvent.setup().click(await screen.findByRole("button", { name: "Sign in again" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.getByLabelText("Email")).toHaveValue("ana@example.test");
  expect(server.sent("GET /api/v1/setup/status")).toHaveLength(1);   // a recovery may need setup again
});

test("after a server recovery 'Sign in again' leads to setup", async () => {
  signIn({ role: "super_admin", tenant_id: null });
  fakeServer({ "GET /api/v1/organisations": { status: 401, body: { detail: SAID.removed, code: "removed" } },
               "GET /api/v1/setup/status": { body: { needed: true } } });
  render(<App />);
  await userEvent.setup().click(await screen.findByRole("button", { name: "Sign in again" }));
  expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toBeInTheDocument();
});

test("a 401 that lands while signing out shows the plain sign-in, not 'signed out' news", async () => {
  signIn({});
  const summary = deferred();
  const leaving = deferred();
  fakeServer({ "GET /api/v1/tenants/t1/dashboard/summary": () => summary.promise,
               "GET /api/v1/tenants/t1/dashboard/departments": never,
               "GET /api/v1/tenants/t1/dashboard/campaigns": never,
               "GET /api/v1/tenants/t1/dashboard/trend": never,
               "POST /api/v1/auth/logout": () => leaving.promise,
               "GET /api/v1/setup/status": { body: { needed: false } } });
  render(<App />);
  await userEvent.setup().click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("heading", { name: "Signing out" })).toBeInTheDocument();
  summary.resolve({ status: 401, body: { detail: SAID.signed_out, code: "signed_out" } });
  await new Promise((r) => setTimeout(r, 0));
  leaving.resolve({ body: { status: "logged_out" } });
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "You are signed out" })).toBeNull();
});

test("the next sign-in starts clean: no old reason comes back after signing out again", async () => {
  signIn({ email: "ana@example.test" });
  const server = endedBy({ status: 401, body: { detail: SAID.idle, code: "idle" } });
  const steps = signInSteps({ role: "org_admin", tenant_id: "t1", email: "ana@example.test",
                              department_scope: null, signed_in_until: "2026-10-09T08:00:00Z" });
  Object.entries(steps).forEach(([route, answer]) => server.on(route, answer));
  server.on("POST /api/v1/auth/logout", { body: { status: "logged_out" } });
  render(<App />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Sign in again" }));
  await user.type(await screen.findByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await user.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: TITLES.idle })).toBeNull();
});
