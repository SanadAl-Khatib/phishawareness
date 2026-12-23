// The Users table and two-step sign-in (Phase 6b; Phase 6 Gate 1 Q6): who
// has set it up, and an administrator resetting someone's lost one - behind a
// code of the administrator's OWN authenticator (a step-up: a session alone
// resets nobody). A wrong code is said in the dialog; it never signs the
// administrator out.
import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import ManageUsers from "./ManageUsers.jsx";
import { checkedAgain } from "../twoStep.js";
import { announced, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";

const USERS = "/api/v1/tenants/t1/manage/users";
const RESET = `POST ${USERS}/u3/reset-two-step`;
const ME = "admin@example.test";
const row = (id, email, role, status, two_step, extra = {}) => ({
  id, email, role, department_scope: null, created_at: "2026-09-01T10:00:00Z", status,
  confirmed: status !== "invited", two_step, ...extra });
const ROWS = [
  row("u1", ME, "org_admin", "active", true),
  row("u2", "other.admin@example.test", "org_admin", "active", true),
  row("u3", "op@example.test", "operator", "active", true),
  row("u4", "new@example.test", "dept_viewer", "invited", false, { department_scope: "Finance" }),
  row("u5", "viewer@example.test", "dept_viewer", "active", false, { department_scope: "Finance" }),
  row("u6", "gone@example.test", "operator", "disabled", true),
];
const AFTER = ROWS.map((u) => (u.id === "u3" ? { ...u, two_step: false } : u));
const WRONG = "That code is not right. Type the code your authenticator app shows now.";
const LOCKED = "Too many wrong codes for this account - codes are not checked again for a while.";
const TITLE = "Reset two-step sign-in for op@example.test?";
const DONE = "Two-step sign-in was reset for op@example.test. They set it up again at their next sign-in.";

function usersScreen(routes = {}, role = "org_admin") {
  signIn({ email: ME, role });
  const server = fakeServer({ [`GET ${USERS}`]: { body: ROWS }, ...routes });
  render(<ManageUsers tenantId="t1" currentEmail={ME} role={role} />);
  return { server, user: userEvent.setup() };
}
const rowOf = async (email) => (await screen.findByText(email)).closest("tr");
const buttons = async (email) => within(await rowOf(email)).queryAllByRole("button").map((b) => b.textContent);
const resetButton = async (email = "op@example.test") =>
  within(await rowOf(email)).getByRole("button", { name: "Reset two-step sign-in" });

// The dialog for op@example.test, open.
async function resetting(routes, role) {
  const { server, user } = usersScreen(routes, role);
  await user.click(await resetButton());
  const dialog = screen.getByRole("dialog", { name: TITLE });
  const field = within(dialog).getByLabelText("Code from your own authenticator app");
  return { server, user, dialog, field };
}
const send = (dialog) => within(dialog).getByRole("button", { name: "Reset two-step sign-in" });

describe("who has two-step sign-in", () => {
  test("the table says for every account whether it is set up", async () => {
    usersScreen();
    await screen.findByText("op@example.test");
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent))
      .toEqual(["Email", "Role", "Department", "Status", "Confirmed", "Two-step sign-in", "Actions"]);
    const cell = async (email) => within(await rowOf(email)).getAllByRole("cell")[4].textContent;
    expect(await cell("op@example.test")).toBe("Set up");
    expect(await cell("viewer@example.test")).toBe("Not set up");
    expect(await cell("new@example.test")).toBe("Not set up");
    expect(await cell("gone@example.test")).toBe("Set up");
  });

  test("only an account that has it - and that this administrator manages - can be reset", async () => {
    usersScreen();
    expect(await buttons("op@example.test")).toEqual(["Edit", "Send reset link", "Reset two-step sign-in", "Remove"]);
    expect(await buttons("gone@example.test")).toEqual(["Edit", "Reset two-step sign-in", "Remove"]);
    expect(await buttons("viewer@example.test")).toEqual(["Edit", "Send reset link", "Remove"]);
    expect(await buttons("new@example.test")).toEqual(["Edit", "Resend invitation", "Remove"]);
    expect(await buttons(ME)).toEqual([]);                                    // nobody resets themselves
    expect(await buttons("other.admin@example.test")).toEqual([]);            // the super administrator's
  });

  test("the super administrator resets organisation administrators too", async () => {
    usersScreen({}, "super_admin");
    expect(await buttons("other.admin@example.test"))
      .toEqual(["Edit", "Send reset link", "Reset two-step sign-in", "Remove"]);
  });

  test("the button is described by its row, like the others", async () => {
    usersScreen();
    expect(await resetButton()).toHaveAccessibleDescription("op@example.test");
  });
});

describe("resetting someone's two-step sign-in", () => {
  test("asks first: a dialog that says whose, what happens, and wants the administrator's own code", async () => {
    const { server, dialog, field } = await resetting();
    expect(dialog).toHaveAccessibleDescription(
      "op@example.test can no longer use their authenticator app or recovery codes, and is signed out "
      + "everywhere. At their next sign-in they set two-step sign-in up again. They are told by email that "
      + "you did this.");
    expect(field).toHaveFocus();
    expect(field).toBeRequired();
    expect(field).toHaveAttribute("autocomplete", "one-time-code");
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(field).toHaveAttribute("maxlength", "64");
    expect(field).toHaveAccessibleDescription(
      /^It proves that it is you doing this\. Each code works once: .* wait for the next one\. A recovery code does not work here\.\s*$/);
    expect(within(dialog).getByRole("alert")).toBeEmptyDOMElement();          // there before any refusal
    expect(within(dialog).getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Reset two-step sign-in", "Cancel"]);
    expect(server.sent(RESET)).toHaveLength(0);
  });

  test("with the code: it is reset, the dialog goes, the table is read again and it is said", async () => {
    const { server, user, dialog, field } = await resetting({
      [`GET ${USERS}`]: [{ body: ROWS }, { body: AFTER }], [RESET]: { body: { reset: "u3" } } });
    await user.type(field, "123456");
    await user.click(send(dialog));
    await announced("status", DONE);
    expect(server.sent(RESET)[0].json()).toEqual({ code: "123456" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(`GET ${USERS}`)).toHaveLength(2);
    expect(within(await rowOf("op@example.test")).getAllByRole("cell")[4]).toHaveTextContent("Not set up");
    expect(await buttons("op@example.test")).toEqual(["Edit", "Send reset link", "Remove"]);
    expect(screen.getByRole("status")).toHaveFocus();          // the button that opened it is gone
  });

  test("a wrong code is said in the dialog, the field emptied for the next one - nobody is signed out", async () => {
    const signedOut = vi.fn();
    window.addEventListener("phish-unauthorized", signedOut);
    const { server, user, dialog, field } = await resetting({
      [RESET]: { status: 403, body: { detail: WRONG, code: "wrong_code" } } });
    await user.type(field, "000000");
    await user.click(send(dialog));
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(WRONG));
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(field.getAttribute("aria-describedby").split(" ")).toContain(within(dialog).getByRole("alert").id);
    expect(screen.getByRole("dialog", { name: TITLE })).toBeInTheDocument();
    expect(send(dialog)).not.toHaveAttribute("aria-disabled");      // ready for the next code
    expect(signedOut).not.toHaveBeenCalled();
    expect(server.sent(`GET ${USERS}`)).toHaveLength(1);        // nothing changed: nothing to read again
    window.removeEventListener("phish-unauthorized", signedOut);
  });

  test("a locked administrator is told until when - local time - their codes are not checked", async () => {
    // the Date at midday, running on (review FX96): the page and this expectation each ask whether the end is
    // today - a midnight between the two reads made them two different days
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 10, 23, 12, 0, 0));
    onTestFinished(() => vi.useRealTimers());
    const until = inMinutes(14);
    const { user, dialog, field } = await resetting({ [RESET]: {
      status: 429, headers: { "Retry-After": "840" }, body: { detail: LOCKED, code: "locked", until } } });
    await user.type(field, "000000");
    await user.click(send(dialog));
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent)
      .toBe(`${LOCKED} Try again after ${checkedAgain(until)}.`));
    expect(field).toHaveValue("");              // no code outlives a lock (N3949)
  });

  test("any other refusal is said in the dialog too, and the code stays", async () => {
    const said = "This account has not set up two-step sign-in - there is nothing to reset.";
    const { user, dialog, field } = await resetting({ [RESET]: { status: 409, body: { detail: said } } });
    await user.type(field, "123456");
    await user.click(send(dialog));
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(said));
    expect(field).toHaveValue("123456");
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  test("a focus the administrator moved elsewhere meanwhile stays where they put it", async () => {
    const held = deferred();
    const { user, dialog, field } = await resetting({ [RESET]: () => held.promise });
    await user.type(field, "000000");
    await user.click(send(dialog));
    const cancel = within(dialog).getByRole("button", { name: "Cancel" });
    cancel.focus();
    held.resolve({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(WRONG));
    expect(cancel).toHaveFocus();
  });

  test("Cancel closes it: nothing is sent, and the focus is back on the row's button", async () => {
    const { server, user, dialog, field } = await resetting();
    await user.type(field, "123456");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await resetButton()).toHaveFocus();
    expect(server.sent(RESET)).toHaveLength(0);
    await user.click(await resetButton());                         // opened again: nothing typed is kept
    expect(within(screen.getByRole("dialog")).getByLabelText("Code from your own authenticator app")).toHaveValue("");
  });

  test("the dialog is one account's: opened for another row it starts fresh (review FX1)", async () => {
    const { user, field } = await resetting({}, "super_admin");
    await user.type(field, "123456");
    // (a real browser makes the table inert meanwhile; nothing typed for one account may reach another)
    await user.click(await resetButton("other.admin@example.test"));
    const other = screen.getByRole("dialog", { name: "Reset two-step sign-in for other.admin@example.test?" });
    expect(within(other).getByLabelText("Code from your own authenticator app")).toHaveValue("");
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
  });

  test("so does Escape", async () => {
    const { server, dialog } = await resetting();
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(await resetButton()).toHaveFocus();
    expect(server.sent(RESET)).toHaveLength(0);
  });

  test("an empty field sends nothing", async () => {
    const { server, user, dialog, field } = await resetting();
    expect(send(dialog)).toBeDisabled();
    await user.type(field, "   ");
    expect(send(dialog)).toBeDisabled();
    act(() => { field.form.requestSubmit(); });          // a script submitting passes the disabled button
    await new Promise((r) => setTimeout(r, 0));
    expect(server.sent(RESET)).toHaveLength(0);
  });

  test("while it is being reset: no second request, no Cancel, no Escape", async () => {
    const held = deferred();
    const { server, user, dialog, field } = await resetting({
      [`GET ${USERS}`]: [{ body: ROWS }, { body: AFTER }], [RESET]: () => held.promise });
    await user.type(field, "123456");
    await user.click(send(dialog));
    const busy = await within(dialog).findByRole("button", { name: "Resetting..." });
    expect(busy).toHaveAttribute("aria-disabled", "true");
    expect(busy).not.toBeDisabled();                    // keeps the focus (FX9)
    await user.click(busy);
    await user.type(field, "{Enter}");
    act(() => { field.form.requestSubmit(); });
    const cancel = within(dialog).getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveAttribute("aria-disabled", "true");
    await user.click(cancel);
    fireEvent.keyDown(dialog, { key: "Escape" });
    expect(screen.getByRole("dialog", { name: TITLE })).toBeInTheDocument();
    held.resolve({ body: { reset: "u3" } });
    await announced("status", DONE);
    expect(server.sent(RESET)).toHaveLength(1);
  });

  test("it starts clean: what an earlier action said is gone", async () => {
    const { user } = usersScreen({
      [`POST ${USERS}/u3/reset-password`]: { status: 503, body: { detail: "No email is configured." } } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Send reset link" }));
    await announced("alert", "No email is configured.");
    await user.click(await resetButton());
    expect(screen.getAllByRole("alert").every((a) => a.textContent === "")).toBe(true);
  });

  test("so is what an earlier action reported", async () => {
    const { user } = usersScreen({
      [`POST ${USERS}/u4/resend-invite`]: { body: { sent_to: "new@example.test", outbox: false } } });
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Resend invitation" }));
    await announced("status", "Invitation sent again to new@example.test.");
    await user.click(await resetButton());
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });

  test("the next code is checked without the last refusal still showing", async () => {
    const held = deferred();
    const { user, dialog, field } = await resetting({
      [RESET]: [{ status: 403, body: { detail: WRONG, code: "wrong_code" } }, () => held.promise] });
    await user.type(field, "000000");
    await user.click(send(dialog));
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(WRONG));
    await user.type(field, "111111");
    await user.click(send(dialog));
    await within(dialog).findByRole("button", { name: "Resetting..." });
    expect(within(dialog).getByRole("alert")).toBeEmptyDOMElement();
    held.resolve({ status: 403, body: { detail: WRONG, code: "wrong_code" } });
    await waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(WRONG));
  });

  test("a focus moved elsewhere while the table is read again stays where it was put", async () => {
    const again = deferred();
    const { user, dialog, field } = await resetting({
      [`GET ${USERS}`]: [{ body: ROWS }, () => again.promise], [RESET]: { body: { reset: "u3" } } });
    await user.type(field, "123456");
    await user.click(send(dialog));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    const elsewhere = screen.getByRole("button", { name: "+ Invite user" });
    elsewhere.focus();
    again.resolve({ body: AFTER });
    await announced("status", DONE);
    expect(elsewhere).toHaveFocus();
  });

  test("not while another action on the table is still running", async () => {
    const held = deferred();
    const { user } = usersScreen({ [`POST ${USERS}/u4/resend-invite`]: () => held.promise });
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Resend invitation" }));
    const button = await resetButton();
    expect(button).toHaveAttribute("aria-disabled", "true");
    await user.click(button);
    expect(screen.queryByRole("dialog")).toBeNull();
    held.resolve({ body: { sent_to: "new@example.test", outbox: false } });
    await announced("status", "Invitation sent again to new@example.test.");
  });

  test("a table that cannot be read again after the reset says so - the reset is still said", async () => {
    const { user, dialog, field } = await resetting({
      [`GET ${USERS}`]: [{ body: ROWS }, { status: 500, body: { detail: "It could not be read." } }],
      [RESET]: { body: { reset: "u3" } } });
    await user.type(field, "123456");
    await user.click(send(dialog));
    await announced("status", DONE);
    await announced("alert", "It could not be read.");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("status")).toHaveFocus();
  });
});
