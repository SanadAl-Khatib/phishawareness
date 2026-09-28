import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { getSession } from "./api.js";
import { deferred, fakeServer, signIn } from "./test/server.js";

const dashboard = (tid, answer) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, answer]));

describe("a department viewer", () => {
  test("without a department sees why, loads nothing, and can sign out", async () => {
    signIn({ role: "dept_viewer", department_scope: null });
    const server = fakeServer({ "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
                                "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    expect(screen.getByRole("heading", { name: "No department yet" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(
      "This account has no department yet - ask your administrator to set one, then sign in again.");
    expect(server.requests).toHaveLength(0);
    await userEvent.setup().click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(getSession()).toBeNull();
  });

  test("with a department, the console opens", async () => {
    signIn({ role: "dept_viewer", department_scope: "Finance" });
    const server = fakeServer(dashboard("t1", { status: 500, body: { detail: "not in this test" } }));
    render(<App />);
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/t1/dashboard/summary")).toHaveLength(1));
    expect(screen.queryByRole("heading", { name: "No department yet" })).toBeNull();
  });
});

test("a server still busy after the one retry: the view says so calmly", async () => {
  signIn({ role: "super_admin", tenant_id: null });
  localStorage.setItem("phish_org", "o1");
  const busy = { status: 503, body: { detail: "The server is busy - try again in a moment." },
                 headers: { "Retry-After": "0" } };
  const server = fakeServer({
    "GET /api/v1/organisations": { body: [{ id: "o1", name: "Contoso", created_at: null,
                                            users: 1, invited: 0, employees: 3 }] },
    ...dashboard("o1", busy) });
  render(<App />);
  expect(await screen.findByText("Couldn't load overview: The server is busy - try again in a moment."))
    .toBeInTheDocument();
  expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(2);
});

describe("signing out (review FX3)", () => {
  test("sign-in is offered only once the server has ended the old session", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    const held = deferred();
    fakeServer({ ...dashboard("t1", { status: 500, body: { detail: "not in this test" } }),
                 "POST /api/v1/auth/logout": () => held.promise,
                 "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Signing out" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Password")).toBeNull();
    held.resolve({ body: { status: "logged_out" } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  test("a link used while signed in waits for the old session to end before sign-in", async () => {
    signIn({ email: "someone.else@example.test" });
    const held = deferred();
    fakeServer({
      "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new@example.test",
                                                     organisation: "Contoso", expires_at: null } },
      "POST /api/v1/account/link/complete": { body: { email: "new@example.test", purpose: "invite" } },
      "POST /api/v1/auth/logout": () => held.promise });
    render(<App initialLink={"T".repeat(43)} />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("New password"), "violet-harbor-ceramic-47");
    await user.type(screen.getByLabelText("Repeat the password"), "violet-harbor-ceramic-47");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByRole("button", { name: /Saving/ })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sign in" })).toBeNull();
    held.resolve({ body: { status: "logged_out" } });
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(getSession()).toBeNull();
  });
});
