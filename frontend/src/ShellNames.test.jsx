// Phase 8, S1: the console's account block and its navigation have names. Tests find what is the person's own
// (email, role, Account, Sign out) inside the group "Your account" and the views' tabs inside the navigation
// "Pages" (N1120: the portal's name - it was "Sections") - wherever the layout puts them (the sidebar, since S7).
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, sections, signIn } from "./test/server.js";

const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

test("one navigation named Pages holds the tabs; one group named Your account holds the person's own", async () => {
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer(dashboard("t1"));
  render(<App />);
  await screen.findByRole("banner");
  expect(screen.getAllByRole("navigation").map((nav) => nav.getAttribute("aria-label"))).toEqual(["Pages"]);
  expect(within(sections()).getAllByRole("link").map((b) => b.textContent))
    .toEqual(["Overview", "People", "Trends", "How this score is calculated", "Simulations", "Manage", "To review"]);
  expect(screen.getAllByRole("group", { name: "Your account" })).toHaveLength(1);
  const block = accountBlock();
  expect(within(block).getByText("ana@example.test")).toBeInTheDocument();
  expect(within(block).getByText("org admin")).toBeInTheDocument();
  // Account a link to its address, as the sections are (R1c); Sign out a button
  expect(within(block).getAllByRole("link").map((b) => b.textContent)).toEqual(["Account"]);
  expect(within(block).getAllByRole("button").map((b) => b.textContent)).toEqual(["Sign out"]);
});

test("a department viewer's role line names the department, in the same group", async () => {
  signIn({ role: "dept_viewer", tenant_id: "t1", email: "dev@example.test", department_scope: "Finance" });
  fakeServer(dashboard("t1"));
  render(<App />);
  await screen.findByRole("banner");
  expect(within(sections()).getAllByRole("link").map((b) => b.textContent))
    .toEqual(["Overview", "People", "Trends", "How this score is calculated"]);
  expect(within(accountBlock()).getByText("dept viewer - Finance")).toBeInTheDocument();
});
