// The final security review's screens-3: an Export that answers late was saved all the same. The risk scores of
// everybody in one organisation came down while another was on show (neither the file's name nor its content names an
// organisation), or once the account had signed out, in the next person's sign-in at that computer. What was asked for
// is saved now only while the account and the organisation it was asked for are still on show. Only fetch is replaced;
// what the page hands to the browser to save is counted.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, inMinutes, sections, signIn, signInSteps, typeCode } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const NEXT = { role: "org_admin", tenant_id: "t2", email: "next@fabrikam.test", department_scope: null };
const EXPORT = "GET /api/v1/tenants/t1/manage/export/employees.csv";
const RECOMPUTE = "POST /api/v1/tenants/t1/recompute";
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });

let saved;
beforeEach(() => {
  saved = [];
  URL.createObjectURL = () => "blob:scores";
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() { saved.push(this.download); });
  window.history.pushState(null, "", "/");
  localStorage.setItem("phish_org", "t1");
});
afterEach(() => {
  delete URL.createObjectURL;
  delete URL.revokeObjectURL;
});

// the owner, on Contoso, has pressed Export; `answer()` lets its answer come and says what was saved
async function exporting(routes = {}) {
  const late = deferred();
  signIn(OWNER);
  const server = fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/setup/status": { body: { needed: false } },
    "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] },
    [EXPORT]: () => late.promise, ...signInSteps({ ...NEXT, signed_in_until: inMinutes(480) }), ...routes });
  render(<App />);
  const user = userEvent.setup();
  await waitFor(() => expect(screen.getByLabelText("Organisation")).toHaveValue("t1"));
  await user.click(screen.getByRole("button", { name: "Export" }));
  await waitFor(() => expect(server.sent(EXPORT)).toHaveLength(1));
  const answer = async () => {
    await act(async () => { late.resolve({ body: "email,hrs\r\nann@contoso.test,91" }); });
    await settle();
    return saved;
  };
  return { user, server, answer };
}
async function signedInNext(user) {
  const email = await screen.findByLabelText("Email");
  await user.clear(email);
  await user.type(email, NEXT.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
  await screen.findByRole("banner");
}

describe("an Export that answers late", () => {
  test("the organisation still on show: saved", async () => {
    const { answer } = await exporting();
    expect(await answer()).toEqual(["risk_scores.csv"]);
  });

  test("another view of the same organisation: saved", async () => {
    const { user, answer } = await exporting();
    await user.click(within(sections()).getByRole("link", { name: "Trends" }));
    expect(await answer()).toEqual(["risk_scores.csv"]);
  });

  test("another organisation opened meanwhile: not saved", async () => {
    const { user, answer } = await exporting();
    await user.selectOptions(screen.getByLabelText("Organisation"), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t2"));
    expect(await answer()).toEqual([]);
  });

  test("signed out, and the next person signed in: not saved", async () => {
    const { user, answer } = await exporting({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } } });
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await signedInNext(user);
    expect(await answer()).toEqual([]);
  });

  test("the server ended the session meanwhile: not saved, on the signed-out screen", async () => {
    const { user, answer } = await exporting({
      [RECOMPUTE]: { status: 401, body: { detail: "Signed out after inactivity.", code: "idle" } } });
    await user.click(screen.getByRole("button", { name: "Recompute" }));
    await screen.findByRole("heading", { name: "Signed out after inactivity" });
    expect(await answer()).toEqual([]);
  });

  test("an email's link used meanwhile - it signs this account out: not saved", async () => {
    const { user, answer } = await exporting({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
      "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: NEXT.email, organisation: "Fabrikam",
                                                     expires_at: "2099-01-01T00:00:00Z" } },
      "POST /api/v1/account/link/complete": { body: { email: NEXT.email } } });
    await act(async () => { window.location.hash = `#link=${"t".repeat(43)}`; });
    await user.type(await screen.findByLabelText("New password"), "a long passphrase here");
    await user.type(screen.getByLabelText("Repeat the password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    await screen.findByText("Your password is set - sign in with it.");
    expect(await answer()).toEqual([]);
  });

  test("this browser is another account's now: not saved", async () => {
    const { server, answer } = await exporting();
    server.on("GET /api/v1/auth/session", { body: { ...NEXT, signed_in_until: inMinutes(480), now: inMinutes(0) } });
    await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });     // the tab shown again asks
    await screen.findByRole("heading", { name: "Signed in to another account" });
    expect(await answer()).toEqual([]);
  });
});
