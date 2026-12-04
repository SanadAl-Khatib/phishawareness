// Phase 8's fix round, A-11 (WCAG 3.3.2): the command palette's field says, where the eye looks, what it searches -
// a placeholder naming this palette's own groups: pages always, organisations for a super administrator, people while
// an organisation is open, campaigns for Manage's roles. Its name is those words too (changed on purpose: A-5 -
// it stayed "Search the console"); the palette keeps that name.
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
// changed on purpose (A-5): the field is named with the words it shows - found in the palette, which keeps its name
const field = () => within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox");

async function palette(profile, routes = {}) {
  window.history.replaceState(null, "", "/");
  signIn(profile);
  fakeServer({ ...reads("t1"), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  const user = userEvent.setup();
  return user;
}

describe("the palette's field says what it searches (A-11)", () => {
  test("an organisation administrator: pages, people and campaigns", async () => {
    const user = await palette({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    await user.keyboard("{Control>}k{/Control}");
    expect(field()).toHaveAttribute("placeholder", "Search pages, people and campaigns");
    expect(field()).toHaveAccessibleName("Search pages, people and campaigns");      // changed on purpose (A-5)
  });

  test("a department viewer: pages and people", async () => {
    const user = await palette({ role: "dept_viewer", tenant_id: "t1", email: "di@example.test",
                                 department_scope: "Finance" });
    await user.keyboard("{Control>}k{/Control}");
    expect(field()).toHaveAttribute("placeholder", "Search pages and people");
  });

  test("a super administrator with no organisation open: pages and organisations", async () => {
    const user = await palette({ role: "super_admin", tenant_id: null, email: "owner@example.test" },
                               { "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } });
    await user.keyboard("{Control>}k{/Control}");
    expect(field()).toHaveAttribute("placeholder", "Search pages and organisations");
  });

  test("a super administrator with an organisation open: pages, organisations, people and campaigns", async () => {
    localStorage.setItem("phish_org", "t1");
    const user = await palette({ role: "super_admin", tenant_id: null, email: "owner@example.test" },
                               { "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } });
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await user.keyboard("{Control>}k{/Control}");
    expect(field()).toHaveAttribute("placeholder", "Search pages, organisations, people and campaigns");
  });
});
