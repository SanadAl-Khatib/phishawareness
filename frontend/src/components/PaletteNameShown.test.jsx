// Phase 8, the accessibility re-review's A-5 (WCAG 2.5.3, after A-11): the command palette's field shows one set of
// words - its placeholder, "Search pages, people and campaigns" (by this palette's groups) - and was named another,
// "Search the console": a person who speaks what they see was matched on "Search" alone. Now its name is the words it
// shows. The dialog keeps its own name (its title is for a screen reader only - nothing of it is shown). Only fetch is
// replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = (tid) => `/api/v1/tenants/${tid}/dashboard`;
const reads = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D(tid)}/${p}`, NOT_HERE]));
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const palette = () => screen.getByRole("dialog", { name: "Search the console" });
const field = () => within(palette()).getByRole("combobox");

async function opened(profile, routes = {}) {
  window.history.replaceState(null, "", "/");
  signIn(profile);
  fakeServer({ ...reads("t1"), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  await user.keyboard("{Control>}k{/Control}");
  return user;
}

describe("the palette's field is named with the words it shows (A-5)", () => {
  test.each([
    ["an organisation administrator", { role: "org_admin", tenant_id: "t1", email: "ana@example.test" }, {},
     "Search pages, people and campaigns"],
    ["a department viewer", { role: "dept_viewer", tenant_id: "t1", email: "di@example.test",
                              department_scope: "Finance" }, {}, "Search pages and people"],
    ["a super administrator, no organisation open", { role: "super_admin", tenant_id: null,
                                                      email: "owner@example.test" },
     { "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } }, "Search pages and organisations"],
  ])("%s: its name is its placeholder", async (_, profile, routes, words) => {
    await opened(profile, routes);
    await waitFor(() => expect(field()).toHaveAttribute("placeholder", words));
    expect(field()).toHaveAccessibleName(words);
  });

  test("the dialog keeps its own name: its title is for a screen reader only", async () => {
    await opened({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    expect(within(palette()).getByRole("heading", { name: "Search the console" })).toHaveClass("sr-only");
  });
});
