// The user's word of 23 December 2026 ("sure close it"): a role that ranks higher than the account's present one needs
// a code of the administrator's OWN authenticator, as an invitation does. Until now a stolen session could raise an
// account the thief already had. Save on such a row opens a dialog that says what happens and asks for the code; every
// other Save goes as it always did. The server decides: a Save from an old row may be refused for want of a code.
// Only fetch is replaced.
import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, onTestFinished, test, vi } from "vitest";
import { confirmNetwork } from "../api.js";
import { announced, authenticator, deferred, fakeServer, inMinutes, signIn } from "../test/server.js";
import { AXE_TEST_MS, expectAccessible } from "../test/axe.js";
import { CODE_FIRST, LOCKED_SAID, OWN_CODE, OWN_CODE_HINT, WRONG, WRONG_SAID } from "../test/ownCode.js";
import { checkedAgain } from "../twoStep.js";
import ManageUsers from "./ManageUsers.jsx";

const USERS = "/api/v1/tenants/t1/manage/users";
const LIST = `GET ${USERS}`;
const PATCH = `PATCH ${USERS}/u3`;
const NEEDED = "A higher role needs the code your own authenticator app shows now. Nothing was changed.";
const PAUSE = { status: 401, body: { code: "confirm_again", detail: "Type the code to go on." } };
const account = (id, email, role, more = {}) => ({ id, email, role, department_scope: null, status: "active",
  created_at: "2026-09-01T10:00:00Z", confirmed: true, two_step: true, ...more });
const VIEWER = account("u3", "ana@example.test", "dept_viewer", { department_scope: "Finance" });
const OPERATOR = account("u3", "ana@example.test", "operator");
const ADMIN = account("u3", "ana@example.test", "org_admin");
const OTHER = account("u4", "new@example.test", "operator", { status: "invited", confirmed: false, two_step: false });
const NAMES = { org_admin: "Organisation admin", operator: "Operator", dept_viewer: "Department viewer" };

const rowOf = (email) => [...document.querySelectorAll("th[scope='row']")].find((th) => th.textContent === email)
  .closest("tr");
const inRow = (name) => within(rowOf("ana@example.test")).getByRole("button", { name });
const role = () => screen.getByLabelText("Role of ana@example.test");
const panelAlert = () => document.getElementById("users-err");

// Ana's row in edit with `to` chosen; `now`: her account as the list has it, or the answers to its reads
async function chosen(now, to, answers, as = "super_admin") {
  signIn({ email: "admin@example.test", role: as });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [LIST]: Array.isArray(now) ? now : { body: [now, OTHER] }, [PATCH]: answers });
  render(<main><h1>Manage</h1><ManageUsers tenantId="t1" currentEmail="admin@example.test" role={as} /></main>);
  const user = userEvent.setup();
  await screen.findByText("ana@example.test");
  await user.click(inRow("Edit"));
  await user.selectOptions(role(), to);
  return { server, user };
}
// ... and Save pressed: the dialog, open
async function asked(answers, { now = VIEWER, to = "operator", as } = {}) {
  const { server, user } = await chosen(now, to, answers, as);
  await user.click(inRow("Save"));
  const dialog = screen.getByRole("dialog", { name: "Raise the role of ana@example.test?" });
  return { server, user, dialog, field: within(dialog).getByLabelText(OWN_CODE),
           send: async (code) => {
             await user.type(within(dialog).getByLabelText(OWN_CODE), code);
             await user.click(within(dialog).getByRole("button", { name: "Raise role" }));
           },
           says: (text) => waitFor(() => expect(within(dialog).getByRole("alert").textContent).toBe(text)) };
}

describe("a higher role asks for a code of your own authenticator", () => {
  test.each([["dept_viewer", "operator", "org_admin"], ["operator", "org_admin", "super_admin"],
             ["dept_viewer", "org_admin", "super_admin"]])(
    "%s to %s: a dialog says from which role to which and what it does, and has the focus in the code's field",
    async (from, to, as) => {
      const now = { dept_viewer: VIEWER, operator: OPERATOR }[from];
      const { server, dialog, field } = await asked({ body: now }, { now, to, as });
      expect(dialog).toHaveAccessibleDescription(`ana@example.test goes from ${NAMES[from]} to ${NAMES[to]}, is signed `
        + "out everywhere and signs in again with the new role.");
      expect(field).toHaveFocus();
      expect(field.getAttribute("aria-describedby").split(" ").map((id) => document.getElementById(id)))
        .toEqual([within(dialog).getByText(OWN_CODE_HINT), within(dialog).getByRole("alert")]);
      expect(within(dialog).getAllByRole("button").map((b) => b.textContent)).toEqual(["Raise role", "Cancel"]);
      expect(within(dialog).getByRole("button", { name: "Raise role" })).toBeDisabled();       // no code yet
      expect(server.sent(PATCH)).toHaveLength(0);
    });

  test("an account that is not set up yet is signed in nowhere: nothing is said of it", async () => {
    const invited = { ...VIEWER, status: "invited", confirmed: false, two_step: false };
    const { dialog } = await asked({ body: invited }, { now: invited });
    expect(dialog).toHaveAccessibleDescription("ana@example.test goes from Department viewer to Operator.");
  });

  test("the code goes with it: the dialog goes, the list is read again, the new role is said, the focus is on Edit",
    async () => {
      const again = deferred();
      const { server, dialog, send } = await asked({ body: OPERATOR },
        { now: [{ body: [VIEWER, OTHER] }, () => again.promise] });
      const line = screen.getAllByRole("status").find((s) => !s.closest("[role='dialog']"));
      const heading = screen.getByRole("heading", { name: "Manage" });
      const jumped = vi.fn();                        // the page scrolls to what has the focus: never up to its heading
      heading.addEventListener("focus", jumped);
      await send("123456");
      await waitFor(() => expect(dialog).not.toBeInTheDocument());
      expect(server.sent(PATCH).map((r) => r.json()))
        .toEqual([{ role: "operator", department_scope: "", code: "123456" }]);
      expect(await within(rowOf("ana@example.test")).findByRole("button", { name: "Saving..." })).toHaveFocus();
      again.resolve({ body: [OPERATOR, OTHER] });
      await waitFor(() => expect(line.textContent).toBe("The role of ana@example.test is now Operator."));
      expect(line.closest("[inert]")).toBeNull();                          // the page is heard again by then
      expect(within(rowOf("ana@example.test")).getAllByRole("cell")[0]).toHaveTextContent("Operator");
      await waitFor(() => expect(inRow("Edit")).toHaveFocus());
      expect(jumped).not.toHaveBeenCalled();
      expect(server.sent(LIST)).toHaveLength(2);
    });

  test("a focus moved elsewhere while the list is read again stays where it was put", async () => {
    const again = deferred();
    const { dialog, send } = await asked({ body: OPERATOR }, { now: [{ body: [VIEWER, OTHER] }, () => again.promise] });
    await send("123456");
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    const elsewhere = screen.getByRole("button", { name: "+ Invite user" });
    elsewhere.focus();
    again.resolve({ body: [OPERATOR, OTHER] });
    await announced("status", "The role of ana@example.test is now Operator.");
    expect(elsewhere).toHaveFocus();
  });

  test("a list that cannot be read again says so - the new role is still said", async () => {
    const { send } = await asked({ body: OPERATOR },
      { now: [{ body: [VIEWER, OTHER] }, { status: 500, body: { detail: "It could not be read." } }] });
    await send("123456");
    await announced("status", "The role of ana@example.test is now Operator.");
    await announced("alert", "It could not be read.");
  });

  test("a wrong code: said in the dialog, the field emptied, marked and focused - the next one raises it", async () => {
    const { server, dialog, field, send, says } = await asked([WRONG, { body: OPERATOR }]);
    await send("000000");
    await says(WRONG_SAID);
    expect(field).toHaveValue("");
    expect(field).toHaveFocus();
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveAccessibleDescription(`${OWN_CODE_HINT} ${WRONG_SAID}`);
    expect(panelAlert()).toBeEmptyDOMElement();
    expect(server.sent(LIST)).toHaveLength(1);                             // nothing changed: nothing to read again
    expect(localStorage.getItem("phish_session")).not.toBeNull();          // never taken for an ended session
    await send("654321");
    await waitFor(() => expect(dialog).not.toBeInTheDocument());
    expect(server.sent(PATCH).map((r) => r.json().code)).toEqual(["000000", "654321"]);
  });

  test("a lock says until when", async () => {
    // the Date at midday, running on (review FX96): a midnight between two reads is two days
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(2026, 11, 23, 12, 0, 0));
    onTestFinished(() => vi.useRealTimers());
    const until = inMinutes(14);
    const { field, send, says } = await asked({ status: 429, headers: { "Retry-After": "840" },
                                                body: { detail: LOCKED_SAID, code: "locked", until } });
    await send("000000");
    await says(`${LOCKED_SAID} Try again after ${checkedAgain(until)}.`);
    expect(field).toHaveValue("");
  });

  test("any other refusal is said in the dialog too, and the code stays", async () => {
    const { field, send, says } = await asked({ status: 404, body: { detail: "user not found" } });
    await send("123456");
    await says("user not found");
    expect(field).toHaveValue("123456");
    expect(panelAlert()).toBeEmptyDOMElement();
  });

  test("a code the code to go on used up: not sent again, the dialog says so, its field empty, focused", async () => {
    const app = authenticator();
    const { server, field, send, says } = await asked(PAUSE);
    server.on("POST /api/v1/auth/session/confirm",
              (r) => (app.take(r.json().code) ? { body: { status: "ok" } } : WRONG));
    await send("000100");
    await waitFor(() => expect(server.sent(PATCH)).toHaveLength(1));
    await confirmNetwork("000100");
    await says(CODE_FIRST);
    expect(field).toHaveValue("");
    await waitFor(() => expect(field).toHaveFocus());
    expect(server.sent(PATCH)).toHaveLength(1);
  });

  test("an answer that cannot be read is said as it always was, in the dialog: its code was used", async () => {
    const { field, send, says } = await asked({ body: OPERATOR });
    const fake = globalThis.fetch;
    vi.stubGlobal("fetch", async (url, opts = {}) => (opts.method === "PATCH"
      ? new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } })
      : fake(url, opts)));
    await send("123456");
    await says("The server did not answer properly (200) - try again in a moment.");
    expect(field).toHaveValue("");
  });

  test.each([["Cancel", async (user, dialog) => user.click(within(dialog).getByRole("button", { name: "Cancel" }))],
             ["Escape", async (user, dialog) => { fireEvent.keyDown(dialog, { key: "Escape" }); }]])(
    "%s: back in the row's edit, the role chosen kept, the focus on Save; nothing is sent and the code is forgotten",
    async (_, leave) => {
      const { server, user, dialog, field } = await asked({ body: OPERATOR });
      await user.type(field, "123456");
      await leave(user, dialog);
      expect(dialog).not.toBeInTheDocument();
      expect(role()).toHaveValue("operator");
      expect(inRow("Save")).toHaveFocus();
      expect(server.requests.filter((r) => r.method === "PATCH")).toHaveLength(0);
      await user.click(inRow("Save"));
      expect(within(screen.getByRole("dialog")).getByLabelText(OWN_CODE)).toHaveValue("");
    });

  test("nothing axe finds in the dialog, a wrong code said and marked", { timeout: AXE_TEST_MS }, async () => {
    const { dialog, send, says } = await asked(WRONG);
    await send("000000");
    await says(WRONG_SAID);
    await expectAccessible(dialog);
  });
});

describe("any other Save goes without a code and without a question", () => {
  test.each([
    ["a lower role", ADMIN, "operator", null, { role: "operator", department_scope: "" }],
    ["the lowest role", OPERATOR, "dept_viewer", "HR", { role: "dept_viewer", department_scope: "HR" }],
    ["the same role", OPERATOR, "operator", null, { role: "operator", department_scope: "" }],
    ["the same role with another department", VIEWER, "dept_viewer", "HR",
     { role: "dept_viewer", department_scope: "HR" }],
  ])("%s", async (_, now, to, department, body) => {
    const { server, user } = await chosen(now, to, { body: now });
    if (department) {
      const field = screen.getByLabelText("Department of ana@example.test");
      await user.clear(field);
      await user.type(field, department);
    }
    await user.click(inRow("Save"));
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(inRow("Edit")).toHaveFocus());
    expect(server.sent(PATCH).map((r) => r.json())).toEqual([body]);
    await waitFor(() => expect(server.sent(LIST)).toHaveLength(2));
    expect(screen.getAllByRole("status").every((s) => s.textContent === "")).toBe(true);
  });

  test("paused for this network's code, it goes again by itself: it carried none", async () => {
    const { server, user } = await chosen(ADMIN, "operator", [PAUSE, { body: OPERATOR }]);
    server.on("POST /api/v1/auth/session/confirm", { body: { status: "ok" } });
    await user.click(inRow("Save"));
    await waitFor(() => expect(server.sent(PATCH)).toHaveLength(1));
    await confirmNetwork("000100");
    await waitFor(() => expect(server.sent(PATCH)).toHaveLength(2));
    await waitFor(() => expect(inRow("Edit")).toBeInTheDocument());
  });
});

// The list may be older than the account: another administrator lowered it meanwhile
test("a Save the server wants a code for all the same: the panel says so, the list is read again, the next Save asks",
  async () => {
    const { server, user } = await chosen([{ body: [OPERATOR, OTHER] }, { body: [VIEWER, OTHER] }], "operator",
      { status: 422, body: { detail: NEEDED } }, "org_admin");
    await user.click(inRow("Save"));
    await waitFor(() => expect(panelAlert().textContent).toBe(NEEDED));
    expect(panelAlert()).toHaveAttribute("role", "alert");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(server.sent(LIST)).toHaveLength(2);
    expect(role()).toHaveValue("operator");
    expect(inRow("Save")).toHaveFocus();
    await user.click(inRow("Save"));
    expect(screen.getByRole("dialog"))
      .toHaveAccessibleDescription(expect.stringContaining("goes from Department viewer to Operator"));
    expect(panelAlert()).toBeEmptyDOMElement();                            // the dialog starts clean
    expect(server.sent(PATCH)).toHaveLength(1);
  });

test("any other refusal of a Save leaves the list as it is", async () => {
  const { server, user } = await chosen(ADMIN, "operator", { status: 404, body: { detail: "user not found" } });
  await user.click(inRow("Save"));
  await waitFor(() => expect(panelAlert().textContent).toBe("user not found"));
  expect(server.sent(LIST)).toHaveLength(1);
});

test("no dialog while another row's action is still running", async () => {
  const held = deferred();
  const { server, user } = await chosen(VIEWER, "operator", { body: OPERATOR });
  server.on(`POST ${USERS}/u4/resend-invite`, () => held.promise);
  await user.click(screen.getByRole("button", { name: "Resend invitation" }));
  await user.click(inRow("Save"));
  expect(screen.queryByRole("dialog")).toBeNull();
  held.resolve({ body: { sent_to: "new@example.test", outbox: false } });
  await announced("status", "Invitation sent again to new@example.test.");
});
