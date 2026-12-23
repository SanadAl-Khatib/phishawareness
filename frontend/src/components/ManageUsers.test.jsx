import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import Manage from "./Manage.jsx";
import ManageUsers from "./ManageUsers.jsx";
import { typeOwnCode } from "../test/ownCode.js";
import { announced, deferred, fakeServer } from "../test/server.js";

const USERS = "/api/v1/tenants/t1/manage/users";
const ME = "admin@example.test";
const row = (id, email, role, status = "active", extra = {}) => ({
  id, email, role, department_scope: null, created_at: "2026-09-01T10:00:00Z", status,
  confirmed: status !== "invited", ...extra });
const ROWS = [
  row("u1", ME, "org_admin"),
  row("u2", "other.admin@example.test", "org_admin"),
  row("u3", "op@example.test", "operator"),
  row("u4", "new@example.test", "dept_viewer", "invited", { department_scope: "Finance" }),
  row("u5", "gone@example.test", "operator", "disabled"),
];

function usersScreen(routes = {}, role = "org_admin") {
  const server = fakeServer({ [`GET ${USERS}`]: { body: ROWS }, ...routes });
  render(<ManageUsers tenantId="t1" currentEmail={ME} role={role} />);
  return { server, user: userEvent.setup() };
}
const rowOf = async (email) => (await screen.findByText(email)).closest("tr");

async function openInvite(user) {
  await screen.findByText("op@example.test");
  await user.click(screen.getByRole("button", { name: "+ Invite user" }));
}

describe("the users table", () => {
  test("never shows or promises a password (invitations only)", async () => {
    usersScreen();
    await screen.findByText("op@example.test");
    expect(document.body.textContent).not.toMatch(/one-time password|shown once|initial password/i);
    expect(screen.queryByRole("button", { name: /Reset password|New user/ })).toBeNull();
  });

  test("shows each account's role, department, status and whether its address is confirmed", async () => {
    usersScreen();
    const row = await rowOf("new@example.test");
    expect(within(row).getByRole("rowheader")).toHaveTextContent("new@example.test");
    expect(within(row).getAllByRole("cell").map((c) => c.textContent).slice(0, 4))
      .toEqual(["Department viewer", "Finance", "Invited", "No"]);
    const op = within(await rowOf("op@example.test")).getAllByRole("cell").map((c) => c.textContent);
    expect(op.slice(0, 4)).toEqual(["Operator", "-", "Active", "Yes"]);
  });

  test("invited rows can be sent again; active rows get a reset link; disabled rows neither", async () => {
    usersScreen();
    const names = async (email) => within(await rowOf(email)).queryAllByRole("button").map((b) => b.textContent);
    expect(await names("new@example.test")).toEqual(["Edit", "Resend invitation", "Remove"]);
    expect(await names("op@example.test")).toEqual(["Edit", "Send reset link", "Remove"]);
    expect(await names("gone@example.test")).toEqual(["Edit", "Remove"]);
  });

  test("an org admin cannot act on other organisation admins, nor on their own account", async () => {
    usersScreen();
    const other = await rowOf("other.admin@example.test");
    expect(within(other).queryAllByRole("button")).toHaveLength(0);
    expect(other).toHaveTextContent("Managed by the super administrator");
    const mine = await rowOf(ME);
    expect(within(mine).queryAllByRole("button")).toHaveLength(0);
    expect(mine).toHaveTextContent("you");
  });

  test("nobody acts on their own account, whatever its role", async () => {
    fakeServer({ [`GET ${USERS}`]: { body: ROWS } });
    render(<ManageUsers tenantId="t1" currentEmail="op@example.test" role="super_admin" />);
    const mine = await rowOf("op@example.test");
    expect(within(mine).queryAllByRole("button")).toHaveLength(0);
    expect(mine).not.toHaveTextContent("Managed by the super administrator");
  });

  test("the super admin can act on organisation admins", async () => {
    usersScreen({}, "super_admin");
    const other = await rowOf("other.admin@example.test");
    expect(within(other).getAllByRole("button").map((b) => b.textContent))
      .toEqual(["Edit", "Send reset link", "Remove"]);
  });
});

test("a list that cannot be loaded says why and can be tried again (review FX6)", async () => {
  const server = fakeServer({ [`GET ${USERS}`]: [
    { status: 500, body: { detail: "The database is not reachable." } }, { body: ROWS }] });
  render(<ManageUsers tenantId="t1" currentEmail={ME} role="org_admin" />);
  await announced("alert", "The database is not reachable.");
  expect(screen.queryByText("Loading...")).toBeNull();
  await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("op@example.test")).toBeInTheDocument();
  expect(screen.getByRole("alert")).toBeEmptyDOMElement();
  expect(server.sent(`GET ${USERS}`)).toHaveLength(2);
});

describe("keyboard and screen-reader users (review FX8)", () => {
  test("the invite form opens with the focus in it and closes back to its button", async () => {
    const { user } = usersScreen({ [`POST ${USERS}`]: { status: 201, body: {
      ...row("u9", "op2@example.test", "operator", "invited"), outbox: false } } });
    const region = screen.getByRole("status");                          // there from the start
    expect(region).toBeEmptyDOMElement();
    await openInvite(user);
    const toggle = screen.getByRole("button", { name: "Cancel" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Email")).toHaveFocus();
    await user.type(screen.getByLabelText("Email"), "op2@example.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));
    await announced("status", "Invitation sent to op2@example.test.");
    const again = screen.getByRole("button", { name: "+ Invite user" });
    expect(again).toHaveAttribute("aria-expanded", "false");
    expect(again).toHaveFocus();
  });

  test("a removed account is announced and the focus goes to that message", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const { user } = usersScreen({ [`DELETE ${USERS}/u5`]: { body: { deleted: "u5" } } });
    await user.click(within(await rowOf("gone@example.test")).getByRole("button", { name: "Remove" }));
    await announced("status", "Removed gone@example.test.");
    expect(screen.getByRole("status")).toHaveFocus();
  });
});

describe("row buttons for keyboard and screen-reader users (review FX9 / FX11)", () => {
  test("each row's buttons say which account they act on", async () => {
    usersScreen();
    const row = await rowOf("op@example.test");
    expect(within(row).getByRole("rowheader")).toHaveTextContent("op@example.test");
    for (const b of within(row).getAllByRole("button")) expect(b).toHaveAccessibleDescription("op@example.test");
    expect(screen.getByRole("columnheader", { name: "Actions" })).toBeInTheDocument();
  });

  test("Edit takes the focus to the role; Cancel brings it back to Edit", async () => {
    const { user } = usersScreen();
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Role of new@example.test")).toHaveFocus();
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Cancel" }));
    expect(within(await rowOf("new@example.test")).getByRole("button", { name: "Edit" })).toHaveFocus();
  });

  test("after Save the focus is back on the row's Edit", async () => {
    const { user } = usersScreen({ [`PATCH ${USERS}/u3`]: { body: row("u3", "op@example.test", "operator") } });
    await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Edit" }));
    await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(within(screen.getByText("op@example.test").closest("tr"))
      .getByRole("button", { name: "Edit" })).toHaveFocus());
  });
});

test("a slow save does not pull the focus out of a field being typed in (re-review RL2)", async () => {
  const held = deferred();
  const { user } = usersScreen({ [`PATCH ${USERS}/u3`]: () => held.promise });
  await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Edit" }));
  await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Save" }));
  await user.click(screen.getByRole("button", { name: "+ Invite user" }));
  await user.type(screen.getByLabelText("Email"), "x@example.test");
  held.resolve({ body: row("u3", "op@example.test", "operator") });
  await waitFor(() => expect(within(screen.getByText("op@example.test").closest("tr"))
    .getByRole("button", { name: "Edit" })).toBeInTheDocument());
  expect(screen.getByLabelText("Email")).toHaveFocus();
});

test("Try again keeps the focus on the panel (re-review RL3)", async () => {
  const held = deferred();
  fakeServer({ [`GET ${USERS}`]: [{ status: 500, body: { detail: "The database is not reachable." } },
                                  () => held.promise] });
  render(<ManageUsers tenantId="t1" currentEmail={ME} role="org_admin" />);
  await userEvent.setup().click(await screen.findByRole("button", { name: "Try again" }));
  expect(screen.getByRole("heading", { name: "Console users" })).toHaveFocus();
  held.resolve({ body: ROWS });
  expect(await screen.findByText("op@example.test")).toBeInTheDocument();
});

describe("from the Manage tab", () => {
  test("the Users screen knows who is asking (the super admin may invite organisation admins)", async () => {
    fakeServer({ "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, [`GET ${USERS}`]: { body: ROWS } });
    render(<Manage tenantId="t1" role="super_admin" email="root@example.test" />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Users" }));
    await openInvite(user);
    expect(within(screen.getByLabelText("Role")).getAllByRole("option").map((o) => o.value))
      .toContain("org_admin");
  });
});

describe("inviting", () => {
  test("an org admin may invite operators and department viewers only", async () => {
    const { user } = usersScreen();
    await openInvite(user);
    expect(within(screen.getByLabelText("Role")).getAllByRole("option").map((o) => o.textContent))
      .toEqual(["Operator", "Department viewer"]);
  });

  test("the super admin may also invite organisation admins", async () => {
    const { user } = usersScreen({}, "super_admin");
    await openInvite(user);
    expect(within(screen.getByLabelText("Role")).getAllByRole("option").map((o) => o.textContent))
      .toEqual(["Organisation admin", "Operator", "Department viewer"]);
  });

  test("a department viewer is invited with a department, and the list refreshes", async () => {
    const { server, user } = usersScreen({ [`POST ${USERS}`]: { status: 201, body: {
      ...row("u9", "viewer@example.test", "dept_viewer", "invited", { department_scope: "HR" }), outbox: false } } });
    await openInvite(user);
    await user.type(screen.getByLabelText("Email"), "viewer@example.test");
    await user.selectOptions(screen.getByLabelText("Role"), "dept_viewer");
    const send = screen.getByRole("button", { name: "Send invitation" });
    expect(send).toBeDisabled();                             // a viewer needs a department
    expect(screen.getByLabelText("Email")).toBeRequired();                 // FX13
    expect(screen.getByLabelText("Department")).toBeRequired();
    expect(screen.getByLabelText("Department"))
      .toHaveAccessibleDescription("A department viewer sees only this department.");
    await user.type(screen.getByLabelText("Department"), "HR");
    await typeOwnCode(user);
    await user.click(send);
    await announced("status", "Invitation sent to viewer@example.test.");
    expect(server.sent(`POST ${USERS}`)[0].json())
      .toEqual({ email: "viewer@example.test", role: "dept_viewer", department_scope: "HR", code: "123456" });
    await waitFor(() => expect(server.sent(`GET ${USERS}`)).toHaveLength(2));
    expect(screen.queryByRole("button", { name: "Send invitation" })).toBeNull();
  });

  test("an operator is invited without a department; a dev server says where the email is", async () => {
    const { server, user } = usersScreen({ [`POST ${USERS}`]: { status: 201, body: {
      ...row("u9", "op2@example.test", "operator", "invited"), outbox: true } } });
    await openInvite(user);
    await user.type(screen.getByLabelText("Email"), "op2@example.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));
    await announced("status", "Development server: the email was saved as a file, not sent. The server console names the file.");
    expect(within(screen.getByText(/Development server/)).queryByRole("link")).toBeNull();
    expect(server.sent(`POST ${USERS}`)[0].json())
      .toEqual({ email: "op2@example.test", role: "operator", code: "123456" });
  });

  test.each([
    [403, "Only the super administrator can invite, change or remove organisation administrators."],
    [409, "That address already has an account."],
    [422, "Enter a valid email address."],
    [502, "The invitation could not be sent: the mail server did not accept it (the server log has its reply). Nothing was created."],
    [503, "The invitation could not be sent: this server cannot send email yet (SMTP_HOST is not set). Nothing was created."],
  ])("a %i refusal is shown as the server words it, and the form stays", async (status, detail) => {
    const { user } = usersScreen({ [`POST ${USERS}`]: { status, body: { detail } } });
    await openInvite(user);
    await user.type(screen.getByLabelText("Email"), "x@example.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));
    await announced("alert", detail);
    expect(screen.getByLabelText("Email")).toHaveValue("x@example.test");
  });

  test("while sending, more clicks or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = usersScreen({ [`POST ${USERS}`]: () => held.promise });
    await openInvite(user);
    await user.type(screen.getByLabelText("Email"), "x@example.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Send invitation" }));
    const button = await screen.findByRole("button", { name: /Sending/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    act(() => { button.form.requestSubmit(); });
    held.resolve({ status: 201, body: { ...row("u9", "x@example.test", "operator", "invited"), outbox: false } });
    await announced("status");
    expect(server.sent(`POST ${USERS}`)).toHaveLength(1);
  });
});

describe("row actions", () => {
  test("resending an invitation says where it went", async () => {
    const { server, user } = usersScreen({ [`POST ${USERS}/u4/resend-invite`]: {
      body: { sent_to: "new@example.test", outbox: false } } });
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Resend invitation" }));
    await announced("status", "Invitation sent again to new@example.test.");
    expect(server.sent(`POST ${USERS}/u4/resend-invite`)).toHaveLength(1);
  });

  test("a reset link is sent only after a yes, and says the old password works until it is used", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const route = `POST ${USERS}/u3/reset-password`;
    const { server, user } = usersScreen({ [route]: { body: { sent_to: "op@example.test", outbox: false } } });
    const button = within(await rowOf("op@example.test")).getByRole("button", { name: "Send reset link" });
    await user.click(button);
    expect(server.sent(route)).toHaveLength(0);
    await user.click(button);
    await announced("status", "Reset link sent to op@example.test.");
    expect(confirm.mock.calls[0][0]).toMatch(/current password keeps working until/);
    expect(server.sent(route)).toHaveLength(1);
  });

  test("changing a role to department viewer asks for the department - never assumes one", async () => {
    const route = `PATCH ${USERS}/u3`;
    const { server, user } = usersScreen({ [route]: { body: row("u3", "op@example.test", "dept_viewer", "active",
                                                                { department_scope: "HR" }) } });
    await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Edit" }));
    const r = await rowOf("op@example.test");
    await user.selectOptions(within(r).getByLabelText("Role of op@example.test"), "dept_viewer");
    const save = within(r).getByRole("button", { name: "Save" });
    expect(save).toBeDisabled();
    const dept = within(r).getByLabelText("Department of op@example.test");   // FX13: why Save waits
    expect(dept).toBeRequired();
    expect(dept).toHaveAccessibleDescription("Enter a department to save.");
    await user.type(within(r).getByLabelText("Department of op@example.test"), "HR");
    await user.click(save);
    await waitFor(() => expect(server.sent(route)).toHaveLength(1));
    expect(server.sent(route)[0].json()).toEqual({ role: "dept_viewer", department_scope: "HR" });
    await waitFor(() => expect(server.sent(`GET ${USERS}`)).toHaveLength(2));
  });

  test("changing a department viewer to operator clears the department", async () => {
    const route = `PATCH ${USERS}/u4`;
    const { server, user } = usersScreen({ [route]: { body: row("u4", "new@example.test", "operator", "invited") } });
    await user.click(within(await rowOf("new@example.test")).getByRole("button", { name: "Edit" }));
    const r = await rowOf("new@example.test");
    await user.selectOptions(within(r).getByLabelText("Role of new@example.test"), "operator");
    await user.click(within(r).getByRole("button", { name: "Save" }));
    await typeOwnCode(user);                                   // a higher role: RaiseRole.test.jsx
    await user.click(screen.getByRole("button", { name: "Raise role" }));
    await waitFor(() => expect(server.sent(route)).toHaveLength(1));
    expect(server.sent(route)[0].json()).toEqual({ role: "operator", department_scope: "", code: "123456" });
  });

  test("an org admin's role list in a row has no organisation admin", async () => {
    const { user } = usersScreen();
    await user.click(within(await rowOf("op@example.test")).getByRole("button", { name: "Edit" }));
    const r = await rowOf("op@example.test");
    expect(within(within(r).getByLabelText("Role of op@example.test")).getAllByRole("option")
      .map((o) => o.value)).toEqual(["operator", "dept_viewer"]);
  });

  test("removing asks first; a refusal is shown as the server words it", async () => {
    vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    const route = `DELETE ${USERS}/u3`;
    const detail = "Only the super administrator can invite, change or remove organisation administrators.";
    const { server, user } = usersScreen({ [route]: { status: 403, body: { detail } } });
    const remove = within(await rowOf("op@example.test")).getByRole("button", { name: "Remove" });
    await user.click(remove);                                  // "no"
    expect(server.sent(route)).toHaveLength(0);
    await user.click(remove);                                  // "yes"
    await announced("alert", detail);
    expect(server.sent(route)).toHaveLength(1);
  });

  test("removing an account refreshes the list", async () => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const route = `DELETE ${USERS}/u5`;
    const { server, user } = usersScreen({ [route]: { body: { deleted: "u5" } } });
    await user.click(within(await rowOf("gone@example.test")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(server.sent(`GET ${USERS}`)).toHaveLength(2));
    expect(server.sent(route)).toHaveLength(1);
  });

  test("while one row's action runs, every row action waits", async () => {
    const held = deferred();
    const route = `POST ${USERS}/u4/resend-invite`;
    const { server, user } = usersScreen({ [route]: () => held.promise });
    const resend = within(await rowOf("new@example.test")).getByRole("button", { name: "Resend invitation" });
    await user.click(resend);
    expect(resend).toHaveTextContent("Resending...");                   // words, not "..." (FX9)
    expect(resend).toHaveAttribute("aria-disabled", "true");
    expect(resend).not.toBeDisabled();                                  // keeps the focus
    const others = within(await rowOf("op@example.test")).getAllByRole("button");
    for (const b of others) expect(b).toHaveAttribute("aria-disabled", "true");
    await user.click(others[0]);                                        // Edit: nothing opens
    expect(screen.queryByLabelText("Role of op@example.test")).toBeNull();
    await user.click(resend);
    held.resolve({ body: { sent_to: "new@example.test", outbox: false } });
    await announced("status");
    expect(server.sent(route)).toHaveLength(1);
  });
});
