// The second step of the console's sign-in (Phase 6b): after a right
// password nobody is signed in - the authenticator's code (or a recovery
// code) comes next, or, for an account without an authenticator, setting
// two-step sign-in up. Only fetch is replaced (src/test/server.js).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import Entrance from "./Entrance.jsx";
import { localTime } from "../time.js";
import { checkedAgain } from "../twoStep.js";
import { CODE, LOGIN, announced, deferred, fakeServer, inMinutes, typeCode } from "../test/server.js";

const STATUS = "GET /api/v1/setup/status";
const STATE = "GET /api/v1/auth/login/state";
const CANCEL = "POST /api/v1/auth/login/cancel";
const START = "POST /api/v1/auth/totp/start";
const CONFIRM = "POST /api/v1/auth/totp/confirm";

const PROFILE = { role: "operator", tenant_id: "t1", email: "op@example.test", department_scope: null,
                  signed_in_until: "2026-10-11T04:00:00+00:00" };
const EXPIRES = inMinutes(5);
const step = (next) => ({ body: { next, expires_at: EXPIRES, email: "op@example.test" } });
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"] };
const KEY2 = { secret: "GEZD GNBV GY3T QOJQ", uri: "otpauth://totp/y", qr: ["111", "101", "111"] };
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH", "JJJJ-KKKK-LLLL-MMMM"];
const QR_NAME = "QR code with this account's key for the authenticator app - the same key is written below";

const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const TOO_MANY = "Too many wrong codes - sign in again with your password.";
const ENDED = "This sign-in has ended - sign in again with your password.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const NO_SECRET = "There is nothing to confirm yet - show the QR code again and scan it first.";
// this page's sign-in is no longer the one the browser is in the middle of (review FX14)
const replaced = { status: 403, body: { detail: "missing or invalid CSRF token", code: "not_this_sign_in" } };
const OTHER_SIGN_IN = "Another sign-in was started in this browser, so this one cannot go on - sign in again with your "
  + "password.";
// until when - said where it is read out (review FX6): with the code field, or straight after the heading
const FINISH = `Finish by ${localTime(EXPIRES)} - after that, sign in again with your password.`;
const KEY_CHANGED = "This key is no longer the one waiting - another sign-in to this account asked for a "
  + "new one. Delete the entry you just added in the app, scan the QR code shown now, and type the code the "
  + "app then shows.";
const wrong = (tries_left) => ({ status: 401, body: { detail: WRONG, code: "wrong_code", tries_left } });
const startAgain = (detail) => ({ status: 401, body: { detail, code: "start_again" } });
const TITLES = { code: "Enter your code", set_up: "Set up two-step sign-in" };

// The entrance of a server that is set up, after a right password: at the second step.
async function atSecondStep(next, routes = {}) {
  const server = fakeServer({ [STATUS]: { body: { needed: false } }, [LOGIN]: step(next), ...routes });
  const onSession = vi.fn();
  const user = userEvent.setup();
  render(<Entrance onSession={onSession} />);
  await user.type(await screen.findByLabelText("Email"), "op@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("heading", { name: TITLES[next] });
  return { server, onSession, user };
}
const said = (role, text) => waitFor(() => expect(screen.getByRole(role).textContent).toBe(text));
const codeField = () => screen.getByLabelText("Code from your authenticator app");
// what describes a field: the text of the elements it points at, in that order (an empty one says nothing)
const describedBy = (field) => field.getAttribute("aria-describedby").split(" ")
  .map((id) => document.getElementById(id).textContent).filter(Boolean).join(" ");

describe("a sign-in that another one replaced in this browser", () => {
  // the sign-in screens: the password typed, the code step, a code typed, the password again - 0.6 s alone, up to 3.4 s beside three whole suites (FX120b)
  test("at the code step: back to the password, told why - the other sign-in is left alone", async () => {
    const { server, onSession, user } = await atSecondStep("code", { [CODE]: replaced });
    await typeCode(user, "123456");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await announced("status", OTHER_SIGN_IN);
    expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");
    expect(server.requests.map((r) => r.path)).not.toContain("/api/v1/auth/login/cancel");
    expect(onSession).not.toHaveBeenCalled();
  }, 20_000);

  test("at the set-up, asking for the key: the same", async () => {
    await atSecondStepThatEnds({ [START]: replaced });
    await announced("status", OTHER_SIGN_IN);
  });

  test("at the set-up, confirming the key: the same", async () => {
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: replaced });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await announced("status", OTHER_SIGN_IN);
  });
});

describe("the code step", () => {
  test("a right password signs nobody in: the code comes next - for whom, and until when", async () => {
    const { onSession } = await atSecondStep("code");
    expect(screen.getByRole("heading", { name: "Enter your code" })).toHaveFocus();
    expect(screen.getByText("Signing in as op@example.test. Open your authenticator app and type the "
                            + "6-digit code it shows for PhishAwareness.")).toBeInTheDocument();
    expect(codeField()).toHaveAttribute("autocomplete", "one-time-code");
    expect(codeField()).toHaveAttribute("inputmode", "numeric");
    expect(codeField()).toBeRequired();
    expect(codeField()).toHaveAttribute("maxlength", "64");            // the server takes no more
    expect(describedBy(codeField())).toBe(FINISH);
    expect(screen.getByText(FINISH)).toHaveClass("field-hint");
    expect(screen.queryByLabelText("Password")).toBeNull();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();            // there before any refusal
    expect(onSession).not.toHaveBeenCalled();
  });

  test("the right code signs in with the profile", async () => {
    const { server, onSession, user } = await atSecondStep("code", {
      [CODE]: { body: { ...PROFILE, recovery_codes_left: null } } });
    await typeCode(user, "123456");
    await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE, { recoveryCodesLeft: null }));
    expect(server.sent(CODE)[0].json()).toEqual({ code: "123456" });
  });

  test("a wrong code says so with the tries left, empties the field and puts the focus in it", async () => {
    const { onSession, user } = await atSecondStep("code", { [CODE]: [wrong(4), wrong(1)] });
    await typeCode(user, "000000");
    await said("alert", `${WRONG} 4 tries left.`);
    expect(codeField()).toHaveValue("");
    expect(codeField()).toHaveFocus();
    expect(codeField()).toHaveAccessibleDescription(`${WRONG} 4 tries left. ${FINISH}`);     // read with the field
    expect(onSession).not.toHaveBeenCalled();
    await typeCode(user, "111111");
    await said("alert", `${WRONG} 1 try left.`);
  });

  test("the next code is checked without the last refusal still showing", async () => {
    const held = deferred();
    const { user } = await atSecondStep("code", { [CODE]: [wrong(4), () => held.promise] });
    await typeCode(user, "000000");
    await said("alert", `${WRONG} 4 tries left.`);
    await typeCode(user, "111111");
    await screen.findByRole("button", { name: /Checking/ });
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    held.resolve(wrong(3));
    await said("alert", `${WRONG} 3 tries left.`);
  });

  test("a focus the person moved elsewhere meanwhile stays where they put it", async () => {
    const held = deferred();
    const { user } = await atSecondStep("code", { [CODE]: () => held.promise });
    await typeCode(user, "000000");
    const elsewhere = screen.getByRole("button", { name: "Use a recovery code" });
    elsewhere.focus();
    held.resolve(wrong(4));
    await said("alert", `${WRONG} 4 tries left.`);
    expect(elsewhere).toHaveFocus();
  });

  test("too many wrong codes: back to the password, told why, the address kept", async () => {
    const { onSession, user } = await atSecondStep("code", { [CODE]: startAgain(TOO_MANY) });
    await typeCode(user, "000000");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toHaveFocus();
    await announced("status", TOO_MANY);
    expect(screen.getByRole("status")).toHaveClass("banner-info");
    expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(onSession).not.toHaveBeenCalled();
  });

  test("a locked account says until when - local time - its codes are not checked", async () => {
    // the Date at midday, running on (review FX96): the page and this expectation each ask whether the end is
    // today - a midnight between the two reads made them two different days
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 23, 12, 0, 0));
    onTestFinished(() => vi.useRealTimers());
    const until = inMinutes(14);
    const { user } = await atSecondStep("code", { [CODE]: {
      status: 429, headers: { "Retry-After": "840" }, body: { detail: LOCKED, code: "locked", until } } });
    await typeCode(user, "000000");
    await said("alert", `${LOCKED} Try again after ${checkedAgain(until)}.`);
    expect(screen.getByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
  });

  test("a lock without a time just says it", async () => {
    const { user } = await atSecondStep("code", { [CODE]: { status: 429, body: { detail: LOCKED, code: "locked" } } });
    await typeCode(user, "000000");
    await said("alert", LOCKED);
  });

  test("too many attempts from this address shows the server's sentence, and the code stays", async () => {
    const { user } = await atSecondStep("code", { [CODE]: {
      status: 429, body: { detail: "rate limit exceeded - try again shortly" } } });
    await typeCode(user, "123456");
    await said("alert", "rate limit exceeded - try again shortly");
    expect(codeField()).toHaveValue("123456");                      // nothing was checked: try it again
  });

  test("a recovery code can be used instead - and how many are left goes with the sign-in", async () => {
    const { server, onSession, user } = await atSecondStep("code", {
      [CODE]: { body: { ...PROFILE, recovery_codes_left: 7 } } });
    await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
    const field = screen.getByLabelText("Recovery code");
    expect(field).toHaveFocus();
    expect(field).toHaveAttribute("autocomplete", "off");
    expect(field).not.toHaveAttribute("inputmode");
    expect(field).toHaveAttribute("autocapitalize", "characters");
    expect(field).toHaveAttribute("spellcheck", "false");
    expect(field).toHaveAttribute("maxlength", "64");
    expect(describedBy(field)).toBe(                       // the hint, the (empty) refusal, until when
      `One of the codes you saved when you set up two-step sign-in. Each works once. ${FINISH}`);
    expect(screen.queryByLabelText("Code from your authenticator app")).toBeNull();
    expect(screen.getByText("Signing in as op@example.test. Type one of your recovery codes instead of the "
                            + "code from your authenticator app.")).toBeInTheDocument();
    await user.type(field, "abcd-efgh-jklm-npqr");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE, { recoveryCodesLeft: 7 }));
    expect(server.sent(CODE)[0].json()).toEqual({ code: "abcd-efgh-jklm-npqr" });
  });

  test("a wrong recovery code says so in its own words and stays to be corrected", async () => {
    const { user } = await atSecondStep("code", { [CODE]: wrong(3) });
    await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
    await user.type(screen.getByLabelText("Recovery code"), "abcd-efgh-jklm-npqx");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await said("alert", "That recovery code is not right - check it and type it again. 3 tries left.");
    expect(screen.getByLabelText("Recovery code")).toHaveValue("abcd-efgh-jklm-npqx");
    expect(screen.getByLabelText("Recovery code")).toHaveFocus();
  });

  test("switching between the two starts clean: nothing typed, no refusal", async () => {
    const { user } = await atSecondStep("code", { [CODE]: wrong(3) });
    await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
    await user.type(screen.getByLabelText("Recovery code"), "abcd");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await announced("alert");
    await user.click(screen.getByRole("button", { name: "Use your authenticator app" }));
    expect(codeField()).toHaveValue("");
    expect(codeField()).toHaveFocus();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    expect(screen.queryByLabelText("Recovery code")).toBeNull();
    expect(screen.getByRole("button", { name: "Use a recovery code" })).toBeInTheDocument();
  });

  test("an empty field sends nothing", async () => {
    const { server, user } = await atSecondStep("code");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    await user.type(codeField(), "   ");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    // a script (a password manager) submitting the form passes the disabled button
    act(() => { codeField().form.requestSubmit(); });
    await new Promise((r) => setTimeout(r, 0));
    expect(server.sent(CODE)).toHaveLength(0);
  });

  test("while a code is checked, more clicks, Enter or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, onSession, user } = await atSecondStep("code", { [CODE]: () => held.promise });
    await typeCode(user, "123456");
    const button = await screen.findByRole("button", { name: /Checking/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    await user.type(codeField(), "{Enter}");
    act(() => { button.form.requestSubmit(); });
    await user.click(screen.getByRole("button", { name: "Use another account" }));     // not while it is checked
    const other = screen.getByRole("button", { name: "Use a recovery code" });
    expect(other).toHaveAttribute("aria-disabled", "true");
    await user.click(other);                              // nor the other kind of code
    expect(codeField()).toHaveValue("123456");
    held.resolve({ body: { ...PROFILE, recovery_codes_left: null } });
    await waitFor(() => expect(onSession).toHaveBeenCalledTimes(1));
    expect(server.sent(CODE)).toHaveLength(1);
    expect(server.sent(CANCEL)).toHaveLength(0);
  });

  test("'Use another account' gives the sign-in up first, then offers an empty password form", async () => {
    const held = deferred();
    const password = () => {                                           // the password step leaves the cookie
      document.cookie = "pa_pending_csrf=the-sign-in-s; path=/";
      return step("code");
    };
    const { server, user } = await atSecondStep("code", { [LOGIN]: password, [CANCEL]: () => held.promise });
    await user.click(screen.getByRole("button", { name: "Use another account" }));
    const leaving = await screen.findByRole("button", { name: /Leaving/ });
    expect(leaving).toHaveAttribute("aria-disabled", "true");
    await user.click(leaving);
    await typeCode(user, "123456");                                    // nor a code while leaving
    await user.click(screen.getByRole("button", { name: "Use a recovery code" }));
    expect(screen.queryByLabelText("Recovery code")).toBeNull();
    expect(screen.queryByLabelText("Password")).toBeNull();          // not before the server has answered:
    held.resolve({ body: { status: "cancelled" } });                   // its answer clears the sign-in's cookies
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CANCEL)[0].headers["X-CSRF-Token"]).toBe("the-sign-in-s");
    expect(server.sent(CODE)).toHaveLength(0);
  });

  test("a server that refuses to hear it does not keep anyone at the code step", async () => {
    const { user } = await atSecondStep("code", { [CANCEL]: { status: 500, body: { detail: "boom" } } });
    await user.click(screen.getByRole("button", { name: "Use another account" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});

describe("a page opened in the middle of a sign-in", () => {
  function arrive(routes = {}, props = {}) {
    const server = fakeServer({ [STATUS]: { body: { needed: false } }, ...routes });
    const onSession = vi.fn();
    const user = userEvent.setup();
    render(<Entrance onSession={onSession} {...props} />);
    return { server, onSession, user };
  }
  const midSignIn = () => { document.cookie = "pa_pending_csrf=the-sign-in-s; path=/"; };

  test("goes on at the code step, for that sign-in's account", async () => {
    midSignIn();
    const { server } = arrive({ [STATE]: step("code") });
    expect(await screen.findByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
    expect(screen.getByText(/^Signing in as op@example\.test\./)).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(1);
  });

  test("goes on at setting two-step sign-in up", async () => {
    midSignIn();
    arrive({ [STATE]: step("set_up"), [START]: { body: KEY } });
    expect(await screen.findByRole("heading", { name: "Set up two-step sign-in" })).toBeInTheDocument();
    expect(await screen.findByText(KEY.secret)).toBeInTheDocument();
  });

  test("a sign-in that has ended meanwhile: the password form, told why", async () => {
    midSignIn();
    arrive({ [STATE]: startAgain(ENDED) });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await announced("status", ENDED);
    expect(screen.getByRole("status")).toHaveClass("banner-info");
  });

  test("a server that cannot say: just the password form", async () => {
    midSignIn();
    arrive({ [STATE]: { status: 500, body: { detail: "boom" } } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  test("a browser that is not in the middle of one does not ask", async () => {
    const { server } = arrive();
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(0);
  });

  test("a server that needs setting up shows that first", async () => {
    midSignIn();
    const { server } = arrive({ [STATUS]: { body: { needed: true } } });
    expect(await screen.findByRole("heading", { name: "Set up PhishAwareness" })).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(0);
  });

  test("after an account link it is the link's account that signs in: nothing is resumed", async () => {
    midSignIn();
    const { server } = arrive({}, { arrival: { email: "new@example.test",
                                              notice: "Your password is set - sign in with it." } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("new@example.test");
    await announced("status", "Your password is set - sign in with it.");
    expect(screen.getByRole("status")).toHaveClass("banner-ok");
    expect(server.sent(STATE)).toHaveLength(0);
    expect(server.sent(STATUS)).toHaveLength(0);
  });

  test("another account after an account link: that link's address is not offered again", async () => {
    const { user } = arrive({ [LOGIN]: step("code"), [CANCEL]: { body: { status: "cancelled" } } },
                            { arrival: { email: "new@example.test", notice: "Your password is set - sign in with it." } });
    await user.type(await screen.findByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await user.click(await screen.findByRole("button", { name: "Use another account" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  test("an answer to an earlier question changes nothing (StrictMode asks twice, as main.jsx renders)", async () => {
    midSignIn();
    const late = deferred();
    fakeServer({ [STATUS]: [() => late.promise, { body: { needed: false } }], [STATE]: step("code") });
    render(<React.StrictMode><Entrance onSession={vi.fn()} /></React.StrictMode>);
    expect(await screen.findByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
    late.resolve({ body: { needed: true } });            // the first question's answer, after the second's
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByRole("heading", { name: "Enter your code" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Set up PhishAwareness" })).toBeNull();
  });
});

describe("setting two-step sign-in up", () => {
  const appCode = () => screen.getByLabelText("Code the app shows");

  test("shows the key as a QR code and as text, for the account signing in, and until when", async () => {
    const { server, onSession } = await atSecondStep("set_up", { [START]: { body: KEY } });
    expect(screen.getByRole("heading", { name: "Set up two-step sign-in" })).toHaveFocus();
    expect(screen.getByText(/^Signing in as op@example\.test\./)).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: QR_NAME })).toBeInTheDocument();
    expect(screen.getByText(KEY.secret)).toBeInTheDocument();
    expect(appCode()).toHaveAttribute("autocomplete", "one-time-code");
    expect(appCode()).toHaveAttribute("inputmode", "numeric");
    expect(appCode()).toBeRequired();
    expect(appCode()).toHaveAttribute("maxlength", "64");
    expect(screen.getByText(/^Signing in as op@example\.test\./)).toHaveTextContent(new RegExp(
      `this account has none yet\\. ${FINISH.replace(/[.]/g, "\\.")}$`));
    expect(screen.getAllByText(/Finish by/)).toHaveLength(1);
    expect(screen.getByText(/^In the app, add an account and scan this QR code\./)).toHaveTextContent(
      "If the app still has a PhishAwareness entry from an earlier try that was not finished, delete it "
      + "first - its codes do not work.");
    expect(server.sent(START)).toHaveLength(1);
    expect(onSession).not.toHaveBeenCalled();
  });

  test("the key can be copied - without the spaces it is shown with", async () => {
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY } });
    await user.click(await screen.findByRole("button", { name: "Copy key" }));
    await announced("status", "Key copied.");
    expect(await navigator.clipboard.readText()).toBe("JBSWY3DPEHPK3PXP");
  });

  test("a browser that cannot copy says to type it", async () => {
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY } });
    await screen.findByText(KEY.secret);
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    await user.click(screen.getByRole("button", { name: "Copy key" }));
    await announced("status", "Could not copy it - select the key and copy it yourself.");
  });

  // "I have saved them" asks the server whose session the browser holds now: another tab may have signed in
  // meanwhile - any account, before or after this set-up (review FX8, re-review RR2, final review F1)
  const NOW = "GET /api/v1/auth/session";
  const sessionOf = (email) => ({ body: { ...PROFILE, email } });

  test("the app's code finishes it: the recovery codes are shown before the console opens", async () => {
    const { server, onSession, user } = await atSecondStep("set_up", {
      [START]: { body: KEY }, [CONFIRM]: { body: { ...PROFILE, recovery_codes: CODES } },
      [NOW]: sessionOf(PROFILE.email) });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    expect(await screen.findByRole("heading", { name: "Save your recovery codes" })).toHaveFocus();
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "123456" });
    expect(within(screen.getByRole("list", { name: "Recovery codes" })).getAllByRole("listitem")
      .map((li) => li.textContent)).toEqual(CODES);
    expect(screen.queryByRole("img")).toBeNull();                       // the key is not shown any more
    expect(onSession).not.toHaveBeenCalled();
    expect(server.sent(NOW)).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await waitFor(() => expect(onSession).toHaveBeenCalledTimes(1));
    expect(onSession).toHaveBeenCalledWith(PROFILE);
    expect(server.sent(NOW)[0].headers["X-CSRF-Token"]).toBeUndefined();    // a plain question
  });

  async function atTheCodes(now, { storedBefore } = {}) {
    const { server, onSession, user } = await atSecondStep("set_up", {
      [START]: { body: KEY }, [CONFIRM]: { body: { ...PROFILE, recovery_codes: CODES } }, [NOW]: now });
    if (storedBefore) localStorage.setItem("phish_session", JSON.stringify({ ...PROFILE, email: storedBefore }));
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await screen.findByRole("heading", { name: "Save your recovery codes" });
    return { server, onSession, user };
  }
  const OTHER = "Another account was signed in in this browser meanwhile, so this one cannot open here. "
    + "Two-step sign-in is set up - sign in again with your password and a code.";

  test("another account signed in meanwhile keeps the browser: back to the password, told why (review FX8)",
    async () => {
      const { onSession, user } = await atTheCodes(sessionOf("someone.else@example.test"));
      const theirs = { ...PROFILE, email: "someone.else@example.test" };
      localStorage.setItem("phish_session", JSON.stringify(theirs));      // another tab signed in
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      expect(onSession).not.toHaveBeenCalled();
      await said("status", OTHER);
      expect(screen.getByLabelText("Email")).toHaveValue(PROFILE.email);
      expect(JSON.parse(localStorage.getItem("phish_session"))).toEqual(theirs);   // left alone
    });

  test("an account signed in BEFORE the set-up is no reason to refuse - the newest sign-in opens (re-review RR2)",
    async () => {
      const { onSession, user } = await atTheCodes(sessionOf(PROFILE.email), { storedBefore: "bob@example.test" });
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE));    // as the code step does
    });

  test("that account signing in AGAIN after the set-up is refused - the browser is its (final review F1)",
    async () => {
      const { onSession, user } = await atTheCodes(sessionOf("bob@example.test"), { storedBefore: "bob@example.test" });
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      await said("status", OTHER);
      expect(onSession).not.toHaveBeenCalled();
    });

  test("the same account in other letters still opens (review FX8)", async () => {
    const { onSession, user } = await atTheCodes(sessionOf(PROFILE.email.toUpperCase()));
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE));
  });

  test("a sign-in that has ended meanwhile: back to the password, told that the set-up stands", async () => {
    const { onSession, user } = await atTheCodes(
      { status: 401, body: { detail: "You are signed out.", code: "signed_out" } });
    const signedOut = vi.fn();
    window.addEventListener("phish-unauthorized", signedOut);
    try {
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
      await said("status", "Two-step sign-in is set up, but this sign-in has ended - sign in again with your "
                           + "password and a code.");
      expect(onSession).not.toHaveBeenCalled();
      expect(signedOut).not.toHaveBeenCalled();           // a plain question: it signs nothing out
    } finally {
      window.removeEventListener("phish-unauthorized", signedOut);
    }
  });

  // a pause is not an end (review R4, FX18): the network changed while the codes were being saved - the
  // session is alive and waits for the code; the codes screen must not say "this sign-in has ended"
  test("a session paused for this network's code is not taken for an ended one: the console opens (FX18)",
    async () => {
      const { onSession, user } = await atTheCodes(
        { status: 401, body: { detail: "Type the code to go on.", code: "confirm_again" } });
      await user.click(screen.getByRole("button", { name: "I have saved them" }));
      await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE));
      expect(screen.queryByText(/this sign-in has ended/)).toBeNull();
    });

  test("no usable answer: it opens - the console's session watch asks again at once", async () => {
    const { onSession, user } = await atTheCodes({ status: 503, body: { detail: "Busy." } });
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await waitFor(() => expect(onSession).toHaveBeenCalledWith(PROFILE));
  });

  test("a wrong code says so with the tries left, and the key stays to be scanned again", async () => {
    const { server, onSession, user } = await atSecondStep("set_up", {
      [START]: { body: KEY }, [CONFIRM]: wrong(4) });
    await user.type(await screen.findByLabelText("Code the app shows"), "000000");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await said("alert", `${WRONG} 4 tries left.`);
    expect(appCode()).toHaveValue("");
    expect(appCode()).toHaveFocus();
    expect(appCode()).toHaveAccessibleDescription(`${WRONG} 4 tries left.`);
    expect(screen.getByText(KEY.secret)).toBeInTheDocument();
    expect(server.sent(START)).toHaveLength(1);
    expect(onSession).not.toHaveBeenCalled();
  });

  test("the next code is checked without the last refusal still showing", async () => {
    const held = deferred();
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: [wrong(4), () => held.promise] });
    await user.type(await screen.findByLabelText("Code the app shows"), "000000");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await said("alert", `${WRONG} 4 tries left.`);
    await user.type(appCode(), "111111");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await screen.findByRole("button", { name: /Checking/ });
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    held.resolve(wrong(3));
    await said("alert", `${WRONG} 3 tries left.`);
  });

  test("an empty field sends nothing", async () => {
    const { server, user } = await atSecondStep("set_up", { [START]: { body: KEY } });
    await user.type(await screen.findByLabelText("Code the app shows"), "   ");
    expect(screen.getByRole("button", { name: "Finish setting up" })).toBeDisabled();
    act(() => { appCode().form.requestSubmit(); });       // a script submitting passes the disabled button
    await new Promise((r) => setTimeout(r, 0));
    expect(server.sent(CONFIRM)).toHaveLength(0);
  });

  test("a key that is no longer waiting: says so and shows the one that is now", async () => {
    const { server, user } = await atSecondStep("set_up", {
      [START]: [{ body: KEY }, { body: KEY2 }],
      [CONFIRM]: { status: 409, body: { detail: NO_SECRET, code: "no_secret" } } });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await said("alert", KEY_CHANGED);                    // the console's own words: the server's speak of a
    expect(await screen.findByText(KEY2.secret)).toBeInTheDocument();      // control this screen has not
    expect(screen.queryByText(KEY.secret)).toBeNull();
    expect(server.sent(START)).toHaveLength(2);
    expect(appCode()).toHaveValue("");
  });

  test("the key could not be fetched: says why, and 'Try again' asks again", async () => {
    const { server, user } = await atSecondStep("set_up", {
      [START]: [{ status: 500, body: { detail: "It could not be done - try again." } }, { body: KEY }] });
    await said("alert", "It could not be done - try again.");
    expect(screen.queryByLabelText("Code the app shows")).toBeNull();
    expect(screen.queryByText("Loading...")).toBeNull();               // it is not loading any more
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(KEY.secret)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(server.sent(START)).toHaveLength(2);
  });

  test("a sign-in that ended before the key was shown goes back to the password, told why", async () => {
    await atSecondStepThatEnds({ [START]: startAgain(ENDED) });
    await announced("status", ENDED);
    expect(screen.getByLabelText("Email")).toHaveValue("op@example.test");
  });

  test("so does one that ends at the code (set up meanwhile elsewhere, or out of tries)", async () => {
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: startAgain(TOO_MANY) });
    await user.type(await screen.findByLabelText("Code the app shows"), "000000");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    await announced("status", TOO_MANY);
  });

  test("while the code is checked, more clicks, Enter or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: () => held.promise });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    const button = await screen.findByRole("button", { name: /Checking/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();
    await user.click(button);
    await user.type(appCode(), "{Enter}");
    act(() => { button.form.requestSubmit(); });
    await user.click(screen.getByRole("button", { name: "Use another account" }));     // not while it is checked
    held.resolve({ body: { ...PROFILE, recovery_codes: CODES } });
    expect(await screen.findByRole("heading", { name: "Save your recovery codes" })).toBeInTheDocument();
    expect(server.sent(CONFIRM)).toHaveLength(1);
  });

  test("'Use another account' gives the sign-in up", async () => {
    const { server, user } = await atSecondStep("set_up", {
      [START]: { body: KEY }, [CANCEL]: { body: { status: "cancelled" } } });
    await screen.findByText(KEY.secret);
    await user.click(screen.getByRole("button", { name: "Use another account" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveValue("");
    expect(server.sent(CANCEL)).toHaveLength(1);
  });

  test("too many attempts from this address shows the server's sentence, and the code stays", async () => {
    const { server, user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: {
      status: 429, body: { detail: "rate limit exceeded - try again shortly" } } });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await said("alert", "rate limit exceeded - try again shortly");
    expect(appCode()).toHaveValue("123456");                           // nothing was checked: try it again
    expect(server.sent(START)).toHaveLength(1);                        // and the key is still the one waiting
  });

  test("a focus the person moved elsewhere meanwhile stays where they put it", async () => {
    const held = deferred();
    const { user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CONFIRM]: () => held.promise });
    await user.type(await screen.findByLabelText("Code the app shows"), "000000");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    const elsewhere = screen.getByRole("button", { name: "Copy key" });
    elsewhere.focus();
    held.resolve(wrong(4));
    await said("alert", `${WRONG} 4 tries left.`);
    expect(elsewhere).toHaveFocus();
  });

  test("giving it up waits for the server: no code, no second request, no password form before", async () => {
    const held = deferred();
    const { server, user } = await atSecondStep("set_up", { [START]: { body: KEY }, [CANCEL]: () => held.promise });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Use another account" }));
    const leaving = await screen.findByRole("button", { name: /Leaving/ });
    expect(leaving).toHaveAttribute("aria-disabled", "true");
    await user.click(leaving);
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    expect(screen.queryByLabelText("Password")).toBeNull();
    held.resolve({ body: { status: "cancelled" } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(server.sent(CANCEL)).toHaveLength(1);
    expect(server.sent(CONFIRM)).toHaveLength(0);
  });

  test("the saved file of the recovery codes says whose they are", async () => {
    const { user } = await atSecondStep("set_up", {
      [START]: { body: KEY }, [CONFIRM]: { body: { ...PROFILE, recovery_codes: CODES } } });
    await user.type(await screen.findByLabelText("Code the app shows"), "123456");
    await user.click(screen.getByRole("button", { name: "Finish setting up" }));
    await screen.findByRole("heading", { name: "Save your recovery codes" });
    const made = [];
    const { createObjectURL, revokeObjectURL } = URL;
    URL.createObjectURL = (blob) => { made.push(blob); return "blob:recovery-codes"; };
    URL.revokeObjectURL = () => {};
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    try {
      await user.click(screen.getByRole("button", { name: "Download as a text file" }));
    } finally {
      URL.createObjectURL = createObjectURL;
      URL.revokeObjectURL = revokeObjectURL;
    }
    expect((await made[0].text()).split("\r\n")[0]).toBe("PhishAwareness recovery codes for op@example.test");
  });

  test.each([
    ["another key", { body: KEY2 }],
    ["a refusal", { status: 500, body: { detail: "It could not be done - try again." } }],
  ])("an answer to an earlier question (%s) changes nothing (StrictMode asks twice)", async (_name, stale) => {
    const late = deferred();
    fakeServer({ [STATUS]: { body: { needed: false } }, [LOGIN]: step("set_up"),
                 [START]: [() => late.promise, { body: KEY }] });
    const user = userEvent.setup();
    render(<React.StrictMode><Entrance onSession={vi.fn()} /></React.StrictMode>);
    await user.type(await screen.findByLabelText("Email"), "op@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(KEY.secret)).toBeInTheDocument();
    late.resolve(stale);                                 // the first question's answer, after the second's
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByText(KEY.secret)).toBeInTheDocument();
    expect(screen.queryByText(KEY2.secret)).toBeNull();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
  });

  test("works as main.jsx renders it (StrictMode): one key on the screen", async () => {
    fakeServer({ [STATUS]: { body: { needed: false } }, [LOGIN]: step("set_up"), [START]: { body: KEY } });
    const user = userEvent.setup();
    render(<React.StrictMode><Entrance onSession={vi.fn()} /></React.StrictMode>);
    await user.type(await screen.findByLabelText("Email"), "op@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(KEY.secret)).toBeInTheDocument();
    expect(screen.getAllByRole("img")).toHaveLength(1);
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
  });
});

// A sign-in whose second step is refused at once: the set-up screen never stays.
async function atSecondStepThatEnds(routes) {
  fakeServer({ [STATUS]: { body: { needed: false } }, [LOGIN]: step("set_up"), ...routes });
  const user = userEvent.setup();
  render(<Entrance onSession={vi.fn()} />);
  await user.type(await screen.findByLabelText("Email"), "op@example.test");
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Set up two-step sign-in" })).toBeNull());
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
}
