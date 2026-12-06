// A signed-in person's own two-step sign-in (Phase 6b, Gate 1 Q3): how many
// recovery codes are left, ten new ones, and moving to another authenticator
// app - each behind a code (a session alone, left open or stolen, changes
// nothing). A wrong code is said in the form; it never signs anyone out.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import TwoStepPanel from "./TwoStepPanel.jsx";
import { checkedAgain } from "../twoStep.js";
import { localTime } from "../time.js";
import { announced, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";

const STATE = "GET /api/v1/auth/two-step";
const RENEW = "POST /api/v1/auth/two-step/recovery-codes";
const START = "POST /api/v1/auth/two-step/replace/start";
const CONFIRM = "POST /api/v1/auth/two-step/replace/confirm";
const CANCEL = "POST /api/v1/auth/two-step/replace/cancel";
const left = (n) => ({ body: { recovery_codes_left: n } });
const KEY = { secret: "JBSW Y3DP EHPK 3PXP", uri: "otpauth://totp/x", qr: ["101", "010", "111"],
              until: "2026-10-10T09:30:45+00:00" };
const CODES = ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH", "JJJJ-KKKK-LLLL-MMMM"];
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const NO_SECRET = "There is nothing to confirm yet - show the QR code again and scan it first.";
const wrong = { status: 403, body: { detail: WRONG, code: "wrong_code" } };
const NUDGE = "Make new ones - without one, a lost phone locks you out until an administrator resets your "
  + "two-step sign-in.";
const RENEWED = "Your new recovery codes are in use - the earlier ones no longer work.";
const REPLACED = "Your new authenticator app is in use - the old one and the earlier recovery codes no longer "
  + "work. Your other sign-ins were ended.";
const QR_NAME = "QR code with this account's key for the authenticator app - the same key is written below";

function panel(routes = {}) {
  signIn({ email: "op@example.test", role: "operator" });
  const server = fakeServer({ [STATE]: left(7), ...routes });
  const user = userEvent.setup();
  render(<TwoStepPanel email="op@example.test" />);
  return { server, user };
}
const launcher = (name) => screen.findByRole("button", { name });
const formOf = (name) => screen.getByRole("form", { name });
const alertIn = (form) => within(form).getByRole("alert");
const saysIn = (form, text) => waitFor(() => expect(alertIn(form).textContent).toBe(text));

// A flow's form, open: the launcher was used.
async function opened(what, routes) {
  const { server, user } = panel(routes);
  await user.click(await launcher(what));
  const form = formOf(what);
  return { server, user, form };
}
const APP_CODE = "Code from your authenticator app";
const EITHER_CODE = "Code from your current authenticator app, or a recovery code";
const NEW_CODE = "Code the new app shows";

describe("the panel", () => {
  test("says how many recovery codes are left and offers the two changes", async () => {
    const { server } = panel();
    expect(screen.getByRole("heading", { level: 2, name: "Two-step sign-in" })).toBeInTheDocument();
    expect(await screen.findByText("You have 7 recovery codes left.")).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Make new recovery codes", "Change authenticator app"]);
    expect(screen.getByRole("status")).toBeEmptyDOMElement();              // there before anything is said
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    expect(server.sent(STATE)).toHaveLength(1);
  });

  test.each([
    [3, "You have 3 recovery codes left."],
    [2, `You have 2 recovery codes left. ${NUDGE}`],
    [1, `You have 1 recovery code left. ${NUDGE}`],
    [0, `You have no recovery codes left. ${NUDGE}`],
  ])("with %i left it says so - and from two down, to make new ones", async (n, said) => {
    panel({ [STATE]: left(n) });
    expect(await screen.findByText(said)).toBeInTheDocument();
  });

  test("while it asks it says so", async () => {
    const held = deferred();
    panel({ [STATE]: () => held.promise });
    expect(screen.getByText("Checking your recovery codes...")).toBeInTheDocument();
    held.resolve(left(7));
    expect(await screen.findByText("You have 7 recovery codes left.")).toBeInTheDocument();
    expect(screen.queryByText("Checking your recovery codes...")).toBeNull();
  });

  test("a count that cannot be read says why; 'Try again' asks again - the changes stay possible", async () => {
    const { server, user } = panel({ [STATE]: [{ status: 500, body: { detail: "It could not be read." } }, left(4)] });
    await announced("alert", "Could not check your recovery codes: It could not be read.");
    expect(screen.queryByText("Checking your recovery codes...")).toBeNull();
    expect(screen.getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Try again", "Make new recovery codes", "Change authenticator app"]);
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("You have 4 recovery codes left.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(server.sent(STATE)).toHaveLength(2);
  });

  test.each([
    ["no number", { status: "ok" }],
    ["text", { recovery_codes_left: "7" }],
    ["nothing", null],
  ])("an answer that is not a count (%s) reads as a sentence", async (_name, body) => {
    panel({ [STATE]: { body } });
    await announced("alert",
      "Could not check your recovery codes: The server did not answer properly (200) - try again in a moment.");
  });

  test("an answer to an earlier question changes nothing (StrictMode asks twice, as main.jsx renders)", async () => {
    signIn({ email: "op@example.test", role: "operator" });
    const late = deferred();
    fakeServer({ [STATE]: [() => late.promise, left(7)] });
    render(<React.StrictMode><TwoStepPanel email="op@example.test" /></React.StrictMode>);
    expect(await screen.findByText("You have 7 recovery codes left.")).toBeInTheDocument();
    late.resolve(left(0));
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByText("You have 7 recovery codes left.")).toBeInTheDocument();
  });

  test("nor does an earlier question's refusal", async () => {
    signIn({ email: "op@example.test", role: "operator" });
    const late = deferred();
    fakeServer({ [STATE]: [() => late.promise, left(7)] });
    render(<React.StrictMode><TwoStepPanel email="op@example.test" /></React.StrictMode>);
    expect(await screen.findByText("You have 7 recovery codes left.")).toBeInTheDocument();
    late.resolve({ status: 500, body: { detail: "It could not be read." } });
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
  });
});

describe("new recovery codes", () => {
  const WHAT = "Make new recovery codes";

  test("asks for the authenticator's code first, and says what new codes do to the old", async () => {
    const { server, form } = await opened(WHAT);
    const field = within(form).getByLabelText(APP_CODE);
    expect(field).toHaveFocus();
    // what the change does is read with the field (review FX5)
    expect(field).toHaveAccessibleDescription(/^New codes replace the ones you have now - those stop working\.\s*$/);
    expect(field).toBeRequired();
    expect(field).toHaveAttribute("autocomplete", "one-time-code");
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(field).toHaveAttribute("maxlength", "64");
    expect(within(form).getByText("New codes replace the ones you have now - those stop working."))
      .toBeInTheDocument();
    expect(alertIn(form)).toBeEmptyDOMElement();
    expect(within(form).getAllByRole("button").map((b) => b.textContent)).toEqual(["Make new codes", "Cancel"]);
    // one change at a time
    expect(screen.queryByRole("button", { name: "Change authenticator app" })).toBeNull();
    expect(screen.queryByRole("button", { name: WHAT })).toBeNull();
    expect(server.sent(RENEW)).toHaveLength(0);
  });

  test("with the code: the new codes are shown - once - and then it says they are in use", async () => {
    const { server, user, form } = await opened(WHAT, {
      [STATE]: [left(2), left(10)], [RENEW]: { body: { recovery_codes: CODES } } });
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    expect(await screen.findByRole("heading", { name: "Save your new recovery codes" })).toHaveFocus();
    expect(server.sent(RENEW)[0].json()).toEqual({ code: "123456" });
    expect(within(screen.getByRole("list", { name: "Recovery codes" })).getAllByRole("listitem")
      .map((li) => li.textContent)).toEqual(CODES);
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.queryByRole("button", { name: "Change authenticator app" })).toBeNull();
    expect(screen.queryByText(/You have \d+ recovery codes? left/)).toBeNull();          // the old count is stale
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await waitFor(() => expect(screen.getAllByRole("status")).toHaveLength(1));           // the codes' own is gone
    await announced("status", RENEWED);
    expect(screen.getByRole("status")).toHaveFocus();
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();           // never shown again
    expect(await screen.findByText("You have 10 recovery codes left.")).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(2);
    expect(screen.getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Make new recovery codes", "Change authenticator app"]);
  });

  test("a count that cannot be read after the change shows no stale number", async () => {
    const { user, form } = await opened(WHAT, {
      [STATE]: [left(2), { status: 500, body: { detail: "It could not be read." } }],
      [RENEW]: { body: { recovery_codes: CODES } } });
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await user.click(await screen.findByRole("button", { name: "I have saved them" }));
    await announced("alert", "Could not check your recovery codes: It could not be read.");
    expect(screen.queryByText(/You have .* left/)).toBeNull();
    await announced("status", RENEWED);
  });

  test("the saved file of the new codes says whose they are", async () => {
    const { user, form } = await opened(WHAT, { [RENEW]: { body: { recovery_codes: CODES } } });
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await screen.findByRole("heading", { name: "Save your new recovery codes" });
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

  test("a wrong code is said in the form, the field emptied for the next one - nobody is signed out", async () => {
    const signedOut = vi.fn();
    window.addEventListener("phish-unauthorized", signedOut);
    const { server, user, form } = await opened(WHAT, { [RENEW]: wrong });
    const field = within(form).getByLabelText(APP_CODE);
    await user.type(field, "000000");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await saysIn(form, WRONG);
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(field.getAttribute("aria-describedby").split(" ")).toContain(alertIn(form).id);
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
    expect(signedOut).not.toHaveBeenCalled();
    expect(server.sent(STATE)).toHaveLength(1);
    window.removeEventListener("phish-unauthorized", signedOut);
  });

  test("a locked account is told until when - local time - and the code stays", async () => {
    // the Date at midday, running on (review FX96): the page and this expectation each ask whether the end is
    // today - a midnight between the two reads made them two different days
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 23, 12, 0, 0));
    onTestFinished(() => vi.useRealTimers());
    const until = inMinutes(14);
    const { user, form } = await opened(WHAT, { [RENEW]: {
      status: 429, headers: { "Retry-After": "840" }, body: { detail: LOCKED, code: "locked", until } } });
    await user.type(within(form).getByLabelText(APP_CODE), "000000");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await saysIn(form, `${LOCKED} Try again after ${checkedAgain(until)}.`);
    expect(within(form).getByLabelText(APP_CODE)).toHaveValue("000000");
  });

  // CHANGED ON PURPOSE (N1565, chat 58): the codes were made all the same - said as made, not as a read to try again
  test("an answer that is not a list of codes is said as made - nothing is shown as codes", async () => {
    const { user, form } = await opened(WHAT, { [RENEW]: { body: { recovery_codes: "AAAA" } } });
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await saysIn(form, "New recovery codes were made, but the server's answer could not be read, so they cannot be "
      + "shown - the codes you had no longer work. Make new recovery codes again to get codes you can save.");
    expect(screen.queryByRole("list", { name: "Recovery codes" })).toBeNull();
  });

  test("the next code is checked without the last refusal still showing", async () => {
    const held = deferred();
    const { user, form } = await opened(WHAT, { [RENEW]: [wrong, () => held.promise] });
    const field = within(form).getByLabelText(APP_CODE);
    await user.type(field, "000000");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await saysIn(form, WRONG);
    expect(within(form).getByRole("button", { name: "Make new codes" })).not.toHaveAttribute("aria-disabled");
    await user.type(field, "111111");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await within(form).findByRole("button", { name: "Making..." });
    expect(alertIn(form)).toBeEmptyDOMElement();
    held.resolve(wrong);
    await saysIn(form, WRONG);
  });

  test("a focus moved elsewhere meanwhile stays where it was put", async () => {
    const held = deferred();
    const { user, form } = await opened(WHAT, { [RENEW]: () => held.promise });
    await user.type(within(form).getByLabelText(APP_CODE), "000000");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    const cancel = within(form).getByRole("button", { name: "Cancel" });
    cancel.focus();
    held.resolve(wrong);
    await saysIn(form, WRONG);
    expect(cancel).toHaveFocus();
  });

  test("Cancel closes the form: nothing is sent, the focus is back on what opened it", async () => {
    const { server, user, form } = await opened(WHAT);
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.getByRole("button", { name: WHAT })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Change authenticator app" })).toBeInTheDocument();
    expect(server.sent(RENEW)).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: WHAT }));       // opened again: nothing typed is kept
    expect(within(formOf(WHAT)).getByLabelText(APP_CODE)).toHaveValue("");
  });

  test("an empty field sends nothing", async () => {
    const { server, user, form } = await opened(WHAT);
    const field = within(form).getByLabelText(APP_CODE);
    expect(within(form).getByRole("button", { name: "Make new codes" })).toBeDisabled();
    await user.type(field, "   ");
    expect(within(form).getByRole("button", { name: "Make new codes" })).toBeDisabled();
    act(() => { form.requestSubmit(); });                // a script submitting passes the disabled button
    await new Promise((r) => setTimeout(r, 0));
    expect(server.sent(RENEW)).toHaveLength(0);
  });

  test("while the code is checked: no second request, and no Cancel", async () => {
    const held = deferred();
    const { server, user, form } = await opened(WHAT, { [RENEW]: () => held.promise });
    const field = within(form).getByLabelText(APP_CODE);
    await user.type(field, "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    const busy = await within(form).findByRole("button", { name: "Making..." });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    expect(busy).not.toBeDisabled();                    // keeps the focus (FX9)
    await user.click(busy);
    await user.type(field, "{Enter}");
    act(() => { form.requestSubmit(); });
    const cancel = within(form).getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveAttribute("aria-disabled", "true");
    await user.click(cancel);
    expect(formOf(WHAT)).toBeInTheDocument();
    held.resolve({ body: { recovery_codes: CODES } });
    expect(await screen.findByRole("heading", { name: "Save your new recovery codes" })).toBeInTheDocument();
    expect(server.sent(RENEW)).toHaveLength(1);
  });

  test("what an earlier change said is gone when the next one starts", async () => {
    const { user, form } = await opened(WHAT, { [RENEW]: { body: { recovery_codes: CODES } } });
    await user.type(within(form).getByLabelText(APP_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await user.click(await screen.findByRole("button", { name: "I have saved them" }));
    await announced("status", RENEWED);
    await user.click(screen.getByRole("button", { name: "Change authenticator app" }));
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
});

describe("another authenticator app", () => {
  const WHAT = "Change authenticator app";
  const ADD = "Add the new app";

  // The second step, open: the first code was accepted and the new app's key is shown.
  async function atNewApp(routes) {
    const { server, user, form } = await opened(WHAT, { [START]: { body: KEY }, ...routes });
    await user.type(within(form).getByLabelText(EITHER_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { name: ADD });
    return { server, user, form: formOf(ADD) };
  }

  test("asks first for the current app's code - or a recovery code, for a lost phone", async () => {
    const { server, form } = await opened(WHAT);
    const field = within(form).getByLabelText(EITHER_CODE);
    expect(field).toHaveFocus();
    expect(field).toBeRequired();
    expect(field).toHaveAttribute("autocomplete", "off");                 // either kind: no number keys
    expect(field).toHaveAttribute("autocapitalize", "characters");
    expect(field).toHaveAttribute("spellcheck", "false");
    expect(field).not.toHaveAttribute("inputmode");
    expect(field).toHaveAttribute("maxlength", "64");
    expect(field).toHaveAccessibleDescription(
      /^First show that it is you\. Your current app keeps working until the new one is set up\. Without the old phone, type one of your recovery codes - it is used up\.\s*$/);
    expect(within(form).getByText("First show that it is you. Your current app keeps working until the new "
                                  + "one is set up.")).toBeInTheDocument();
    expect(within(form).getAllByRole("button").map((b) => b.textContent)).toEqual(["Continue", "Cancel"]);
    expect(screen.queryByRole("button", { name: "Make new recovery codes" })).toBeNull();
    expect(server.sent(START)).toHaveLength(0);
  });

  test("then shows the new app's key - a QR code and text - and asks for the code that app makes", async () => {
    const { server, form } = await atNewApp();
    expect(server.sent(START)[0].json()).toEqual({ code: "123456" });
    expect(within(form).getByRole("img", { name: QR_NAME })).toBeInTheDocument();
    expect(within(form).getByText(KEY.secret)).toBeInTheDocument();
    expect(within(form).getByText("In the new app, add an account and scan this QR code. Your current app "
                                  + "keeps working until you finish.")).toBeInTheDocument();
    const field = within(form).getByLabelText(NEW_CODE);
    // the key comes before the field: the form opens on its heading, not past the key (review FX5)
    expect(within(form).getByRole("heading", { level: 3, name: ADD })).toHaveFocus();
    // until when the key waits, with the field - where it is read out (review FX15, as FX6)
    expect(field.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id).textContent))
      .toEqual(["In the new app, add an account and scan this QR code. Your current app keeps working until you "
                + "finish.", `Finish by ${localTime(KEY.until)} - after that, the key no longer works and you start `
                + "again.", ""]);
    expect(field).toHaveValue("");                                          // not the first step's code
    expect(field).toHaveAttribute("autocomplete", "one-time-code");
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(within(form).getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Copy key", "Use this app", "Cancel"]);
    expect(screen.queryByRole("form", { name: WHAT })).toBeNull();
  });

  test("the new app's code finishes it: new recovery codes, then it says what changed", async () => {
    const { server, user, form } = await atNewApp({
      [STATE]: [left(7), left(10)], [CONFIRM]: { body: { recovery_codes: CODES } } });
    await user.type(within(form).getByLabelText(NEW_CODE), "654321");
    await user.click(within(form).getByRole("button", { name: "Use this app" }));
    expect(await screen.findByRole("heading", { name: "Save your new recovery codes" })).toHaveFocus();
    expect(server.sent(CONFIRM)[0].json()).toEqual({ code: "654321" });
    expect(within(screen.getByRole("list", { name: "Recovery codes" })).getAllByRole("listitem")
      .map((li) => li.textContent)).toEqual(CODES);
    expect(screen.queryByRole("img")).toBeNull();                        // the key is not shown any more
    await user.click(screen.getByRole("button", { name: "I have saved them" }));
    await waitFor(() => expect(screen.getAllByRole("status")).toHaveLength(1));
    await announced("status", REPLACED);
    expect(screen.getByRole("status")).toHaveFocus();
    expect(await screen.findByText("You have 10 recovery codes left.")).toBeInTheDocument();
  });

  test("a wrong first code is said in the form; nothing is shown", async () => {
    const { user, form } = await opened(WHAT, { [START]: wrong });
    const field = within(form).getByLabelText(EITHER_CODE);
    await user.type(field, "000000");
    await user.click(within(form).getByRole("button", { name: "Continue" }));
    await saysIn(form, WRONG);
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(screen.queryByRole("img")).toBeNull();
    expect(formOf(WHAT)).toBeInTheDocument();
  });

  test("a wrong RECOVERY code is said in its own words and stays to be corrected (review FX3)", async () => {
    const { user, form } = await opened(WHAT, { [START]: wrong });
    const field = within(form).getByLabelText(EITHER_CODE);
    await user.type(field, "abcd-efgh-jklm-npqx");
    await user.click(within(form).getByRole("button", { name: "Continue" }));
    await saysIn(form, "That recovery code is not right - check it and type it again.");
    expect(field).toHaveValue("abcd-efgh-jklm-npqx");           // sixteen characters: one typo to mend, not all again
    expect(field).toHaveFocus();
  });

  test("where only the app's code is taken, six letters are still answered as an app code", async () => {
    const { user, form } = await opened("Make new recovery codes", { [RENEW]: wrong });
    const field = within(form).getByLabelText(APP_CODE);
    await user.type(field, "abcdef");
    await user.click(within(form).getByRole("button", { name: "Make new codes" }));
    await saysIn(form, WRONG);
    expect(field).toHaveValue("");
  });

  test("an answer that is not a key reads as a sentence", async () => {
    const { user, form } = await opened(WHAT, { [START]: { body: { secret: "JBSW" } } });
    await user.type(within(form).getByLabelText(EITHER_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Continue" }));
    await saysIn(form, "The server did not answer properly (200) - try again in a moment.");
    expect(screen.queryByRole("heading", { name: ADD })).toBeNull();
  });

  test("a wrong code of the new app is said with the tries its key has left, and the key stays", async () => {
    const { server, user, form } = await atNewApp({
      [CONFIRM]: { status: 403, body: { ...wrong.body, tries_left: 3 } } });
    const field = within(form).getByLabelText(NEW_CODE);
    await user.type(field, "000000");
    await user.click(within(form).getByRole("button", { name: "Use this app" }));
    await saysIn(form, `${WRONG} 3 tries left.`);
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(within(form).getByText(KEY.secret)).toBeInTheDocument();
    expect(server.sent(START)).toHaveLength(1);
  });

  test("a key that is no longer waiting: back to the first step, saying why", async () => {
    const { user, form } = await atNewApp({
      [CONFIRM]: { status: 409, body: { detail: NO_SECRET, code: "no_secret" } } });
    await user.type(within(form).getByLabelText(NEW_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Use this app" }));
    const first = await screen.findByRole("form", { name: WHAT });
    expect(alertIn(first).textContent).toBe(                // the console's own words (review FX6, FX15)
      "The key you scanned is no longer waiting - its half hour is up, or this change was given up or begun "
      + "again somewhere else. Delete the entry you just added in the app, then start again here.");
    const field = within(first).getByLabelText(EITHER_CODE);
    expect(field).toHaveFocus();
    expect(field).toHaveValue("");
    expect(field.getAttribute("aria-describedby").split(" ")).toContain(alertIn(first).id);   // read with it
    expect(screen.queryByRole("img")).toBeNull();
    await user.click(within(first).getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: WHAT }));      // begun afresh: the old reason is gone
    expect(alertIn(formOf(WHAT))).toBeEmptyDOMElement();
  });

  test("a second \"Copy key\" is announced again: the region is emptied first (review FX12)", async () => {
    const { user, form } = await atNewApp();
    const region = within(form).getByRole("status");
    await user.click(within(form).getByRole("button", { name: "Copy key" }));
    await waitFor(() => expect(region).toHaveTextContent("Key copied."));
    // every text the region takes from here on (review FX120, as RecoveryCodes' twin): empty only until the timer
    // says it again - a look after the click could come too late under load
    const texts = [];
    const observer = new MutationObserver(() => texts.push(region.textContent));
    observer.observe(region, { childList: true, characterData: true, subtree: true });
    await user.click(within(form).getByRole("button", { name: "Copy key" }));
    await waitFor(() => expect(region).toHaveTextContent("Key copied."));
    observer.disconnect();
    expect(texts).toEqual(["", "Key copied."]);
  });

  test("a recovery code that begins the change is counted at once - Cancel or not (review FX7)", async () => {
    const { server, user, form } = await atNewApp({ [STATE]: [left(7), left(6)],
                                                    [CANCEL]: { body: { status: "cancelled" } } });
    expect(await screen.findByText("You have 6 recovery codes left.")).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(2);
    await user.click(within(form).getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("You have 6 recovery codes left.")).toBeInTheDocument();
  });

  test("a key that is no longer waiting: the count is asked again (review FX7)", async () => {
    const { server, user, form } = await atNewApp({ [STATE]: [left(7), left(6), left(5)],
      [CONFIRM]: { status: 409, body: { detail: NO_SECRET, code: "no_secret" } } });
    await screen.findByText("You have 6 recovery codes left.");
    await user.type(within(form).getByLabelText(NEW_CODE), "123456");
    await user.click(within(form).getByRole("button", { name: "Use this app" }));
    await screen.findByRole("form", { name: WHAT });
    expect(await screen.findByText("You have 5 recovery codes left.")).toBeInTheDocument();
    expect(server.sent(STATE)).toHaveLength(3);
  });

  test("the last wrong code of the new app: its key is gone - back to the first step, saying why", async () => {
    const { user, form } = await atNewApp({ [CONFIRM]: { status: 403, body: {
      detail: "That code is not right, and that was the last try for this key - start again.",
      code: "wrong_code", tries_left: 0 } } });
    await user.type(within(form).getByLabelText(NEW_CODE), "000000");
    await user.click(within(form).getByRole("button", { name: "Use this app" }));
    const first = await screen.findByRole("form", { name: WHAT });
    expect(alertIn(first).textContent).toBe(
      "That code is not right, and that was the last try for this key: it is no longer waiting. Delete the "
      + "entry you just added in the app, then start again here.");
    expect(within(first).getByLabelText(EITHER_CODE)).toHaveFocus();
    expect(screen.queryByRole("img")).toBeNull();
  });

  test("Cancel at either step closes it, the focus back on what opened it - the current app stays", async () => {
    const { server, user, form } = await atNewApp({ [CANCEL]: { body: { status: "cancelled" } } });
    await user.click(within(form).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.getByRole("button", { name: WHAT })).toHaveFocus();
    expect(server.sent(CONFIRM)).toHaveLength(0);
    expect(server.sent(CANCEL)).toHaveLength(1);           // the new app's key stops waiting at once (review FX15)
    await user.click(screen.getByRole("button", { name: WHAT }));
    await user.click(within(formOf(WHAT)).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    expect(screen.getByRole("button", { name: WHAT })).toHaveFocus();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(server.sent(CANCEL)).toHaveLength(1);           // before a key is shown there is none to give up
  });

  test("a Cancel the server does not hear still closes - the key goes by itself", async () => {
    const { server, user, form } = await atNewApp({ [CANCEL]: { status: 503, body: { detail: "Busy." } } });
    await user.click(within(form).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("form")).toBeNull();
    await waitFor(() => expect(server.sent(CANCEL)).toHaveLength(1));
    expect(screen.getByRole("alert")).toBeEmptyDOMElement();
    expect(screen.getByRole("button", { name: WHAT })).toHaveFocus();
  });
});
