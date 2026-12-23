// Phase 8, the small re-review's R56-2 (the React review) = A56-5 (the accessibility review), WCAG 2.4.3: R-5 moves the
// focus to the view's name when the list of organisations opens one and so REPLACES the Organisations view - but it
// moved it whenever the list held the organisation open, also while Organisations itself was the view chosen and stayed:
// "Create and invite" and "Load sample data" (each reloads the list with the focus on its own button) and "Try again"
// took the focus to the page's h1 though nothing opened - the button pressed lost, the creation's status line cut. Now
// the focus moves only when the view is replaced. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { typeOwnCode } from "./test/ownCode.js";
import { fakeServer, sections, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test" };
const LISTED = "GET /api/v1/organisations";
const h1 = () => screen.getByRole("heading", { level: 1 });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });

beforeEach(() => window.history.pushState(null, "", "/"));
// the owner on Organisations, chosen from the address, with Contoso remembered - the organisation open
async function onOrganisations(lists, routes = {}, hash = "#/organisations") {
  window.history.replaceState(null, "", `/${hash}`);
  localStorage.setItem("phish_org", "t1");
  signIn(OWNER);
  const server = fakeServer({ ...OF("t1"), ...OF("t2"), ...OF("t3"), "GET /api/v1/review": NOT_HERE,
                              [LISTED]: lists, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the Organisations view chosen and staying: its buttons keep the focus (R56-2 = A56-5)", () => {
  test("\"Create and invite\" with an organisation open: the focus stays on \"+ New organisation\"", async () => {
    const { server, user } = await onOrganisations([{ body: LIST }, { body: [...LIST, ORG("t3", "Initech")] }],
      { "POST /api/v1/organisations": { body: { id: "t3", name: "Initech", outbox: null } } });
    await screen.findByRole("rowheader", { name: "Contoso" });
    expect(h1()).toHaveTextContent("Organisations");
    await user.click(screen.getByRole("button", { name: "+ New organisation" }));
    await user.type(screen.getByLabelText("Name"), "Initech");
    await user.type(screen.getByLabelText("First administrator's email"), "boss@initech.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Create and invite" }));
    await screen.findByText(/Initech created/);
    await waitFor(() => expect(server.sent(LISTED)).toHaveLength(2));
    await screen.findByRole("rowheader", { name: "Initech" });
    await settle();
    expect(screen.getByRole("button", { name: "+ New organisation" })).toHaveFocus();
    expect(h1()).toHaveTextContent("Organisations");
  });

  test("\"Load sample data\": the focus stays on its button", async () => {
    const { server, user } = await onOrganisations([{ body: LIST }, { body: [...LIST, ORG("t3", "Sample")] }], {
      "POST /api/v1/seed/synthetic": { body: { tenant_id: "t3", tenant_name: "Sample", employees: 60, campaigns: 8 } },
      "POST /api/v1/tenants/t3/recompute": { body: { status: "ok" } } });
    await user.click(await screen.findByRole("button", { name: "Load sample data" }));
    await screen.findByText(/Sample organisation "Sample" loaded/);
    await waitFor(() => expect(server.sent(LISTED)).toHaveLength(2));
    await screen.findByRole("rowheader", { name: "Sample" });
    await settle();
    expect(screen.getByRole("button", { name: "Load sample data" })).toHaveFocus();
  });

  test("... Organisations chosen from the navigation with an organisation open: the same", async () => {
    const { server, user } = await onOrganisations([{ body: LIST }, { body: [...LIST, ORG("t3", "Sample")] }], {
      "POST /api/v1/seed/synthetic": { body: { tenant_id: "t3", tenant_name: "Sample", employees: 60, campaigns: 8 } },
      "POST /api/v1/tenants/t3/recompute": { body: { status: "ok" } } }, "#/overview");
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await user.click(within(sections()).getByRole("link", { name: "Organisations" }));
    await user.click(await screen.findByRole("button", { name: "Load sample data" }));
    await screen.findByText(/Sample organisation "Sample" loaded/);
    await waitFor(() => expect(server.sent(LISTED)).toHaveLength(2));
    await screen.findByRole("rowheader", { name: "Sample" });
    await settle();
    expect(screen.getByRole("button", { name: "Load sample data" })).toHaveFocus();
  });

  test("\"Try again\" with Organisations chosen: the list opens the remembered organisation behind it - the focus "
    + "stays on the panel's heading", async () => {
    const { server, user } = await onOrganisations([NOT_HERE, { body: LIST }]);
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(server.sent(LISTED)).toHaveLength(2));
    await screen.findByRole("rowheader", { name: "Contoso" });
    await settle();
    expect(screen.getByRole("heading", { name: "All organisations" })).toHaveFocus();
    expect(h1()).toHaveTextContent("Organisations");
  });
});
