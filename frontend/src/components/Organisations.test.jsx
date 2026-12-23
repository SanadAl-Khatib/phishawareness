import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { typeOwnCode } from "../test/ownCode.js";
import { announced, deferred, fakeServer, signIn, signInSteps, typeCode } from "../test/server.js";

const ORGS = "/api/v1/organisations";
const SEED = "POST /api/v1/seed/synthetic";
const org = (id, name, users = 1, invited = 0, employees = 0) =>
  ({ id, name, created_at: "2026-09-20T08:00:00Z", users, invited, employees });
const LIST = [org("o1", "Contoso", 3, 1, 120), org("o2", "Northwind", 1, 0, 40)];
// A tenant's dashboard, answered with refusals: the views are not under test here.
const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

function asSuperAdmin(routes = {}) {
  signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
  const server = fakeServer({ [`GET ${ORGS}`]: { body: LIST }, ...routes });
  render(<App />);
  return { server, user: userEvent.setup() };
}
const tabs = () => within(screen.getByRole("navigation")).getAllByRole("link").map((b) => b.textContent);
const rowOf = async (name) => (await screen.findByRole("rowheader", { name })).closest("tr");

describe("the super admin's organisations", () => {
  test("without a chosen organisation: only the Organisations tab, and no organisation is opened", async () => {
    const { server } = asSuperAdmin();
    expect(await screen.findByRole("heading", { name: "Organisations" })).toBeInTheDocument();
    expect(tabs()).toEqual(["Organisations", "AI provider", "To review"]);   // "To review" needs none (Phase 7a),
    // nor "AI provider" (Phase 9c)
    expect(screen.queryByRole("button", { name: /Export|Recompute/ })).toBeNull();
    expect(server.requests.every((r) => !r.path.includes("/tenants/"))).toBe(true);
  });

  test("the list counts active users, open invitations and people", async () => {
    asSuperAdmin();
    const row = await rowOf("Contoso");
    expect(within(row).getAllByRole("cell").map((c) => c.textContent).slice(0, 3)).toEqual(["3", "1", "120"]);
    expect(within(row).getByRole("button", { name: "Open" })).toHaveAccessibleDescription("Contoso");   // FX11
    expect(screen.getByRole("columnheader", { name: "Actions" })).toBeInTheDocument();
  });

  test("picking one in the header opens its overview, with every tab, and is remembered", async () => {
    const { server, user } = asSuperAdmin(dashboard("o2"));
    const picker = await screen.findByLabelText("Organisation");
    await waitFor(() => expect(within(picker).getAllByRole("option")).toHaveLength(3));
    await user.selectOptions(picker, "o2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o2/dashboard/summary")).toHaveLength(1));
    expect(tabs()).toEqual(["Overview", "People", "Trends", "How this score is calculated", "Simulations", "Manage",
      "Organisations", "AI provider", "To review"]);
    expect(localStorage.getItem("phish_org")).toBe("o2");
    expect(screen.getByRole("button", { name: /Export/ })).toBeInTheDocument();
  });

  test("choosing in the header opens nothing until Open is pressed (review FX10, WCAG 3.2.2)", async () => {
    localStorage.setItem("phish_org", "o1");
    const { server, user } = asSuperAdmin({ ...dashboard("o1"), ...dashboard("o2") });
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(1));
    const open = screen.getByRole("button", { name: "Open organisation" });
    expect(open).toHaveAttribute("aria-disabled", "true");               // o1 is open already
    await user.click(open);                                              // ...and it refuses
    expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Overview" })).toBeInTheDocument();   // o1 still open
    await user.selectOptions(screen.getByLabelText("Organisation"), "o2");   // arrowing through
    expect(server.sent("GET /api/v1/tenants/o2/dashboard/summary")).toHaveLength(0);
    await user.click(open);
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o2/dashboard/summary")).toHaveLength(1));
    expect(document.querySelector('[aria-live="polite"]')).toHaveTextContent("Showing Northwind");
    expect(open).not.toBeDisabled();                     // re-review RM2: a disabled button drops the focus
    expect(open).toHaveAttribute("aria-disabled", "true");

  });

  test("a choice not opened does not carry over to the next account (re-review RL1)", async () => {
    localStorage.setItem("phish_org", "o1");
    const { user } = asSuperAdmin({ ...dashboard("o1"),
      "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
      "GET /api/v1/setup/status": { body: { needed: false } },
      ...signInSteps({ role: "super_admin", tenant_id: null, email: "root@example.test",
                       department_scope: null }) });
    const picker = await screen.findByLabelText("Organisation");
    await waitFor(() => expect(within(picker).getAllByRole("option")).toHaveLength(3));
    await user.selectOptions(picker, "o2");                              // chosen, not opened
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    await user.type(await screen.findByLabelText("Email"), "root@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await typeCode(user);
    const again = await screen.findByLabelText("Organisation");
    await waitFor(() => expect(again).toHaveValue("o1"));                // the open one, not o2
    expect(screen.getByRole("button", { name: "Open organisation" })).toHaveAttribute("aria-disabled", "true");
  });

  test("Open in the list does the same", async () => {
    const { server, user } = asSuperAdmin(dashboard("o1"));
    await user.click(within(await rowOf("Contoso")).getByRole("button", { name: "Open" }));
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(1));
    expect(screen.getByLabelText("Organisation")).toHaveValue("o1");
  });

  test("opening another one from the Organisations tab shows its overview", async () => {
    localStorage.setItem("phish_org", "o1");
    const { server, user } = asSuperAdmin({ ...dashboard("o1"), ...dashboard("o2") });
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(1));
    await user.click(within(screen.getByRole("navigation")).getByRole("link", { name: "Organisations" }));
    expect(within(await rowOf("Contoso")).queryByRole("button", { name: "Open" })).toBeNull();   // open now
    await user.click(within(await rowOf("Northwind")).getByRole("button", { name: "Open" }));
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o2/dashboard/summary")).toHaveLength(1));
    expect(within(screen.getByRole("navigation")).getByRole("link", { name: "Overview" }))
      .toHaveClass("active");
  });

  test("the remembered organisation opens on the next visit", async () => {
    localStorage.setItem("phish_org", "o1");
    const { server } = asSuperAdmin(dashboard("o1"));
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/o1/dashboard/summary")).toHaveLength(1));
  });

  test("a remembered organisation that is gone is not opened", async () => {
    localStorage.setItem("phish_org", "gone");
    const { server } = asSuperAdmin();
    expect(await screen.findByRole("heading", { name: "Organisations" })).toBeInTheDocument();
    expect(server.requests.every((r) => !r.path.includes("/tenants/"))).toBe(true);
  });

  test("when the list cannot be loaded, it says so and can be tried again", async () => {
    const { server, user } = asSuperAdmin({ [`GET ${ORGS}`]: [
      { status: 503, body: { detail: "The server is busy - try again in a moment." } }, { body: LIST }] });
    await announced("alert", "The server is busy - try again in a moment.");
    expect(within(screen.getByLabelText("Organisation")).getAllByRole("option")[0])
      .toHaveTextContent("Could not load");                             // not "Loading..." (FX6)
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await rowOf("Contoso")).toBeInTheDocument();
    expect(server.sent(`GET ${ORGS}`)).toHaveLength(2);
  });
});

test("while an account link page shows, the organisations are not loaded (review FX2)", async () => {
  signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
  const server = fakeServer({ [`GET ${ORGS}`]: { body: LIST },
    "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "x@example.test",
                                                   organisation: "Contoso", expires_at: null } } });
  render(<App initialLink={"T".repeat(43)} />);
  await screen.findByRole("heading", { name: "Accept your invitation" });
  expect(server.sent(`GET ${ORGS}`)).toHaveLength(0);
  await userEvent.setup().click(screen.getByRole("button", { name: "Cancel" }));
  expect(await rowOf("Contoso")).toBeInTheDocument();                  // back: now they load
  expect(server.sent(`GET ${ORGS}`)).toHaveLength(1);
});

describe("switching organisation while an action runs (review FX5)", () => {
  test("a recompute still running for the last organisation does not spill into the next", async () => {
    localStorage.setItem("phish_org", "o1");
    const held = deferred();
    const { user } = asSuperAdmin({ ...dashboard("o1"), ...dashboard("o2"),
                                    "POST /api/v1/tenants/o1/recompute": () => held.promise });
    await user.click(await screen.findByRole("button", { name: /Recompute/ }));
    // busy is aria-disabled (RA15: a disabled button drops the focus) - and free is without it
    expect(screen.getByRole("button", { name: /Recomputing/ })).toHaveAttribute("aria-disabled", "true");
    const picker = screen.getByLabelText("Organisation");
    await user.selectOptions(picker, "o2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    const again = await screen.findByRole("button", { name: /Recompute/ });
    expect(again).not.toHaveAttribute("aria-disabled");
    expect(again).not.toHaveTextContent("Recomputing");
    held.resolve({ status: 500, body: { detail: "scoring failed" } });
    await act(async () => { await held.promise; });
    expect(screen.queryByText(/Recompute failed/)).toBeNull();
    expect(screen.getByRole("button", { name: /Recompute/ })).not.toHaveAttribute("aria-disabled");
  });

  test("the last organisation's late answer does not end the next one's recompute", async () => {
    localStorage.setItem("phish_org", "o1");
    const first = deferred();
    const second = deferred();
    const { user } = asSuperAdmin({ ...dashboard("o1"), ...dashboard("o2"),
                                    "POST /api/v1/tenants/o1/recompute": () => first.promise,
                                    "POST /api/v1/tenants/o2/recompute": () => second.promise });
    await user.click(await screen.findByRole("button", { name: /Recompute/ }));
    await user.selectOptions(screen.getByLabelText("Organisation"), "o2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await user.click(await screen.findByRole("button", { name: /Recompute/ }));
    expect(screen.getByRole("button", { name: /Recomputing/ })).toHaveAttribute("aria-disabled", "true");
    first.resolve({ body: { scored: 1 } });                          // o1's answer, late
    await act(async () => { await first.promise; });
    expect(screen.getByRole("button", { name: /Recomputing/ })).toHaveAttribute("aria-disabled", "true");
    second.resolve({ body: { scored: 2 } });
    expect(await screen.findByRole("button", { name: /^.?\s*Recompute$/ })).not.toHaveAttribute("aria-disabled");
  });

  test("so does an export", async () => {
    localStorage.setItem("phish_org", "o1");
    const held = deferred();
    const { user } = asSuperAdmin({ ...dashboard("o1"), ...dashboard("o2"),
                                    "GET /api/v1/tenants/o1/manage/export/employees.csv": () => held.promise });
    await user.click(await screen.findByRole("button", { name: /Export/ }));
    await user.selectOptions(screen.getByLabelText("Organisation"), "o2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    expect(await screen.findByRole("button", { name: /Export/ })).not.toHaveAttribute("aria-disabled");
    held.resolve({ status: 500, body: { detail: "export broke" } });
    await act(async () => { await held.promise; });
    expect(screen.queryByText(/Export failed/)).toBeNull();
  });
});

test("Try again keeps the focus on the panel (re-review RL3)", async () => {
  const held = deferred();
  const { user } = asSuperAdmin({ [`GET ${ORGS}`]: [
    { status: 503, body: { detail: "The server is busy - try again in a moment." } }, () => held.promise] });
  await user.click(await screen.findByRole("button", { name: "Try again" }));
  expect(screen.getByRole("heading", { name: "All organisations" })).toHaveFocus();   // the panel's, under the view's h1 (S7)
  held.resolve({ body: LIST });
  expect(await rowOf("Contoso")).toBeInTheDocument();
});

describe("creating an organisation", () => {
  async function openForm(user) {
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "+ New organisation" }));
    expect(screen.getByLabelText("Name")).toBeRequired();                 // FX13
    expect(screen.getByLabelText("First administrator's email")).toBeRequired();
    await user.type(screen.getByLabelText("Name"), "  Fabrikam ");
    await user.type(screen.getByLabelText("First administrator's email"), "boss@fabrikam.test");
    await typeOwnCode(user);
  }

  test("creates it with its first admin's invitation, and refreshes the list", async () => {
    const { server, user } = asSuperAdmin({ [`POST ${ORGS}`]: { status: 201, body: {
      ...org("o3", "Fabrikam", 0, 1), outbox: true } } });
    await openForm(user);
    await user.click(screen.getByRole("button", { name: "Create and invite" }));
    await announced("status", "Fabrikam created - invitation sent to boss@fabrikam.test.");
    await announced("status", "Development server: the email was saved as a file, not sent. The server console names the file.");
    expect(within(screen.getByText(/Development server/)).queryByRole("link")).toBeNull();
    expect(server.sent(`POST ${ORGS}`)[0].json())
      .toEqual({ name: "Fabrikam", admin_email: "boss@fabrikam.test", code: "123456" });
    await waitFor(() => expect(server.sent(`GET ${ORGS}`)).toHaveLength(2));
  });

  test.each([
    [409, "An organisation with that name already exists."],
    [409, "That address already has an account."],
    [422, [{ loc: ["body", "name"], msg: "Value error, an organisation needs a name", type: "value_error" }],
     "name: an organisation needs a name."],
    [503, "The invitation could not be sent: this server cannot send email yet (SMTP_HOST is not set). Nothing was created."],
  ])("a %i refusal is shown as the server words it, and the form stays", async (status, detail, shown = detail) => {
    const { user } = asSuperAdmin({ [`POST ${ORGS}`]: { status, body: { detail } } });
    await openForm(user);
    await user.click(screen.getByRole("button", { name: "Create and invite" }));
    await announced("alert", shown);
    expect(screen.getByLabelText("Name")).toHaveValue("  Fabrikam ");
  });

  test("while creating, more clicks or a script submit send nothing more", async () => {
    const held = deferred();
    const { server, user } = asSuperAdmin({ [`POST ${ORGS}`]: () => held.promise });
    await openForm(user);
    await user.click(screen.getByRole("button", { name: "Create and invite" }));
    const button = await screen.findByRole("button", { name: /Creating/ });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    act(() => { button.form.requestSubmit(); });
    held.resolve({ status: 201, body: { ...org("o3", "Fabrikam", 0, 1), outbox: false } });
    await announced("status");
    expect(server.sent(`POST ${ORGS}`)).toHaveLength(1);
  });
});

describe("keyboard and screen-reader users (review FX8)", () => {
  test("the new-organisation form opens with the focus in it and closes back to its button", async () => {
    const { user } = asSuperAdmin({ [`POST ${ORGS}`]: { status: 201, body: {
      ...org("o3", "Fabrikam", 0, 1), outbox: false } } });
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "+ New organisation" }));
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Name")).toHaveFocus();
    await user.type(screen.getByLabelText("Name"), "Fabrikam");
    await user.type(screen.getByLabelText("First administrator's email"), "boss@fabrikam.test");
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Create and invite" }));
    await announced("status", "Fabrikam created");
    const again = screen.getByRole("button", { name: "+ New organisation" });
    expect(again).toHaveAttribute("aria-expanded", "false");
    expect(again).toHaveFocus();
  });

  test("when the sample-data button goes away (404), the focus goes to the reason", async () => {
    const { user } = asSuperAdmin({ [SEED]: { status: 404, body: { detail: "Not Found" } } });
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "Load sample data" }));
    await announced("status", "Sample data is only available on a development server.");
    expect(screen.getByRole("status")).toHaveFocus();
  });
});

describe("Load sample data (development servers only - Gate 1 Q3)", () => {
  const SEEDED = { body: { tenant_id: "o9", tenant_name: "Northwind Trading Co.", employees: 60,
                           campaigns: 8, events: 900 } };

  test("loads a sample organisation, computes its scores and refreshes the list", async () => {
    const { server, user } = asSuperAdmin({ [SEED]: SEEDED,
      "POST /api/v1/tenants/o9/recompute": { body: { scored: 60 } } });
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "Load sample data" }));
    await announced("status", 
      'Sample organisation "Northwind Trading Co." loaded: 60 people, 8 campaigns, scores computed.');
    expect(server.sent("POST /api/v1/tenants/o9/recompute")).toHaveLength(1);
    await waitFor(() => expect(server.sent(`GET ${ORGS}`)).toHaveLength(2));
  });

  test("a server that is not for development (404): the button goes, and why", async () => {
    const { user } = asSuperAdmin({ [SEED]: { status: 404, body: { detail: "Not Found" } } });
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "Load sample data" }));
    await announced("status", "Sample data is only available on a development server.");
    expect(screen.queryByRole("button", { name: "Load sample data" })).toBeNull();
    screen.getAllByRole("alert").forEach((region) => expect(region).toBeEmptyDOMElement());     // nothing alerted
  });

  test("sample data loaded but not scored says both", async () => {
    const { user } = asSuperAdmin({ [SEED]: SEEDED,
      "POST /api/v1/tenants/o9/recompute": { status: 500, body: { detail: "scoring failed" } } });
    await rowOf("Contoso");
    await user.click(screen.getByRole("button", { name: "Load sample data" }));
    await announced("alert", 
      'Sample organisation "Northwind Trading Co." loaded, but its scores could not be computed: scoring failed');
  });

  test("while loading, a second click sends nothing more", async () => {
    const held = deferred();
    const { server, user } = asSuperAdmin({ [SEED]: () => held.promise,
      "POST /api/v1/tenants/o9/recompute": { body: { scored: 60 } } });
    await rowOf("Contoso");
    const button = screen.getByRole("button", { name: "Load sample data" });
    await user.click(button);
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).not.toBeDisabled();                  // keeps the focus (FX9)
    await user.click(button);
    held.resolve(SEEDED);
    await announced("status");
    expect(server.sent(SEED)).toHaveLength(1);
  });
});

describe("everyone else", () => {
  test("an organisation admin sees neither the picker nor the Organisations tab", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    const server = fakeServer(dashboard("t1"));
    render(<App />);
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/t1/dashboard/summary")).toHaveLength(1));
    expect(tabs()).toEqual(["Overview", "People", "Trends", "How this score is calculated", "Simulations", "Manage",
      "To review"]);
    expect(screen.queryByLabelText("Organisation")).toBeNull();
    expect(server.sent(`GET ${ORGS}`)).toHaveLength(0);
  });
});
