// Phase 8's fix round, T1 (found by C5; the user's answer of 29 Nov: "tables scroll inside a named, focusable box")
// with A-16: the eight console tables that scrolled in a bare box each scroll in a region now - named by its panel's
// heading (or, where the panel holds more than the table, by the table's own words), in the Tab order so a keyboard
// can scroll it (axe's scrollable-region-focusable) - as Trends' table and the portal's do. And the rows' repeated
// buttons say which row they belong to: "Delete", "Remove", "Complete", "Open" are described by their row's name, as
// Users' are (A-16). Only fetch and the browser's "are you sure?" are replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { fakeServer, signIn } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import ManageUsers from "./ManageUsers.jsx";
import Organisations from "./Organisations.jsx";
import People from "./People.jsx";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";
import ServiceTokensPanel from "./integration/ServiceTokensPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const CAMPAIGN = { id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest", status: "running",
  scheduled_at: null, external_ref: null, created_at: "2026-11-01T09:00:00Z", targets: 10, events: 4, notice: null };
const PERSON = { id: "e1", full_name: "Ana Lima", email: "ana@example.test", department: "Finance", job_title: "Clerk",
  manager_email: null, seniority_level: "Junior", office_location: null, primary_tools: null, active: true };
const USER = { id: "u1", email: "op@example.test", role: "operator", department_scope: null,
  created_at: "2026-11-01T09:00:00Z", status: "active", confirmed: true, two_step: true };
const TOKEN = { id: "k1", name: "Nightly import", scopes: ["events:write"], created_by: "admin@example.test",
  created_at: "2026-11-01T09:00:00Z", expires_at: "2027-11-01T09:00:00Z", last_used_at: null, revoked_at: null,
  status: "active" };
const ORG = { id: "o1", name: "Contoso", created_at: "2026-11-01T09:00:00Z", users: 2, invited: 1, employees: 30 };
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 };
const ENTRA = { configured: true, tenant_id: "contoso.onmicrosoft.com", source: "tenant", ok: true, error: null,
  entra_tenant_id: "contoso.onmicrosoft.com", client_id_set: true, client_secret_set: true };
const PREVIEW = { users: [{ email: "ana@example.test", full_name: "Ana Lima", department: "Finance",
  job_title: "Clerk", office_location: null, seniority_level: "Staff", directory_id: "d1", enabled: true }] };
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const GP = (id, name, linked) => ({ id, name, status: "In progress", launch_date: null,
  stats: { sent: 10, opened: 3, clicked: 1, submitted: 0, reported: 0 }, linked });

// the region the table scrolls in: named, in the Tab order, and holding that table
async function boxOf(name) {
  const box = await screen.findByRole("region", { name });
  expect(box).toHaveAttribute("tabindex", "0");
  expect(box).toHaveClass("scroll-x");                                  // positioned: .sr-only text stays inside (FB1)
  expect(within(box).getByRole("table")).toBeInTheDocument();
  return box;
}

describe("each console table scrolls in a named box the keyboard reaches (T1)", () => {
  test.each([
    ["Manage's campaigns", { [`GET ${M}/campaigns`]: { body: [CAMPAIGN] } }, () => <ManageCampaigns tenantId="t1" />,
     "Campaigns"],
    ["Manage's employees", { [`GET ${M}/employees`]: { body: [PERSON] } }, () => <ManageRoster tenantId="t1" />,
     "Employees - 1"],
    ["Manage's users", { [`GET ${M}/users`]: { body: [USER] } },
     () => <ManageUsers tenantId="t1" currentEmail="admin@example.test" role="org_admin" />, "Console users"],
    ["the service tokens", { [`GET ${M}/service-tokens`]: { body: [TOKEN] } },
     () => <ServiceTokensPanel tenantId="t1" />, "Service tokens for scripts"],
    ["the organisations", {}, () => <Organisations orgs={[ORG]} error="" onReload={() => {}} current={null}
                                                   onOpen={() => {}} sampleOff={false} onSampleOff={() => {}} />,
     "All organisations"],
    ["People", { "GET /api/v1/tenants/t1/dashboard/employees": { body: [ROW] } },
     () => <People tenantId="t1" onSelect={() => {}} refreshKey={0} />, "All people - sorted by HRS (descending)"],
  ])("%s", async (_, routes, view, name) => {
    signIn({ role: "org_admin" });
    fakeServer(routes);
    render(<main>{view()}</main>);
    await boxOf(name);
  });

  test("the directory's preview - named by its own words", async () => {
    signIn({ role: "org_admin" });
    fakeServer({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                 [`GET ${M}/integration/entra/preview`]: { body: PREVIEW } });
    render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected/);
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await boxOf("Preview (first 1)");
  });

  test("GoPhish's campaigns - named by their own words", async () => {
    signIn({ role: "org_admin" });
    fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                 [`GET ${M}/integration/gophish/campaigns`]: { body: [GP(17, "Invoice lure", true)] } });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected to/);
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    await boxOf("GoPhish campaigns");
  });
});

describe("a row's repeated buttons say whose row it is (A-16)", () => {
  test("Manage's campaigns: Delete", async () => {
    signIn({ role: "org_admin" });
    fakeServer({ [`GET ${M}/campaigns`]: { body: [CAMPAIGN, { ...CAMPAIGN, id: "c2", name: "Parcel notice" }] } });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const deletes = await screen.findAllByRole("button", { name: "Delete" });
    expect(deletes).toHaveLength(2);
    expect(deletes[0]).toHaveAccessibleDescription("Invoice lure");
    expect(deletes[1]).toHaveAccessibleDescription("Parcel notice");
    expect(screen.getByRole("rowheader", { name: "Invoice lure" })).toBeInTheDocument();
  });

  test("Manage's employees: Remove", async () => {
    signIn({ role: "org_admin" });
    fakeServer({ [`GET ${M}/employees`]: { body: [PERSON] } });
    render(<main><ManageRoster tenantId="t1" /></main>);
    expect(await screen.findByRole("button", { name: "Remove" })).toHaveAccessibleDescription("Ana Lima");
    expect(screen.getByRole("rowheader", { name: "Ana Lima" })).toBeInTheDocument();
    // Mark departed names its row in its own name already (its words first, 2.5.3): not twice
    expect(screen.getByRole("button", { name: "Mark departed: Ana Lima" })).not.toHaveAttribute("aria-describedby");
  });

  test("GoPhish's campaigns: Open, Complete and Delete - with why when they cannot be used", async () => {
    signIn({ role: "org_admin" });
    vi.stubGlobal("confirm", () => false);
    fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                 [`GET ${M}/integration/gophish/campaigns`]: { body: [GP(17, "Invoice lure", true),
                                                                      GP(21, "Parcel notice", false)] } });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected to/);
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    const linked = (await screen.findByRole("rowheader", { name: "Invoice lure" })).closest("tr");
    for (const name of ["Complete", "Delete"]) {
      expect(within(linked).getByRole("button", { name })).toHaveAccessibleDescription("Invoice lure");
    }
    expect(within(linked).getByRole("link", { name: /^Open/ })).toHaveAccessibleDescription("Invoice lure");
    const unlinked = screen.getByRole("rowheader", { name: "Parcel notice" }).closest("tr");
    for (const name of ["Complete", "Delete"]) {
      expect(within(unlinked).getByRole("button", { name }))
        .toHaveAccessibleDescription("Parcel notice not linked - sync first");
    }
  });
});
