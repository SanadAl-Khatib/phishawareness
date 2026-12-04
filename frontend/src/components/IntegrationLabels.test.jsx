// Phase 8, O1 (with the audit's Manage and Integration findings and the browser look's question b): every field says
// what it is - each Integration label tied to its field, the campaign control's seven selects and the launch date
// among them, the fields with a placeholder only given a label; the campaign control's grid no longer holds two fixed
// columns (89 px sideways at 320 px); a disabled button says why in words a screen reader hears, not in a tooltip
// alone; "Mark departed" is named with its own words (WCAG 2.5.3); the Campaigns and Employees tables' action columns
// and the Campaigns' Status selects are named.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";

const src = join(process.cwd(), "src");                                    // run from frontend/
const read = (file) => readFileSync(join(src, file), "utf-8");
const M = "/api/v1/tenants/t1/manage";
const CAMPAIGN = { id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest", status: "running",
  scheduled_at: null, external_ref: null, created_at: "2026-11-01T09:00:00Z", targets: 10, events: 4, notice: null };
const PERSON = { id: "e1", full_name: "Ana Lima", email: "ana@example.test", department: "Finance", job_title: "Clerk",
  manager_email: null, seniority_level: "Junior", office_location: null, primary_tools: null, active: true };

describe("every Integration label is tied to its field", () => {
  test.each(["integration/GoPhishControlPanel.jsx", "integration/GoPhishSyncPanel.jsx", "integration/DirectoryPanel.jsx"])(
    "%s: no label of a field stands alone", (file) => {
      const text = read(`components/${file}`);
      expect(text).toMatch(/<label className="int-label" htmlFor=/);
      expect(text).not.toMatch(/<label className="int-label">/);
    });

  test("the campaign control: its seven selects, the launch date and its other fields by their names", () => {
    render(<GoPhishControlPanel tenantId="t1" role="org_admin" />);
    for (const name of ["Email template", "Landing page", "Sending profile", "Target group",
      "Difficulty tier (scoring)", "Vector"]) {
      expect(screen.getByRole("combobox", { name })).toBeInTheDocument();
    }
    expect(screen.getByLabelText("Launch date (blank = now)")).toHaveAttribute("type", "datetime-local");
    for (const name of ["Phishing URL", "Campaign name", "Group name", "Department (blank = everyone)"]) {
      expect(screen.getByRole("textbox", { name })).toBeInTheDocument();
    }
  });

  test("the campaign control's grid fits a phone: no fixed columns, fields that may shrink", () => {
    expect(read("components/integration/GoPhishControlPanel.jsx")).not.toMatch(/gridTemplateColumns/);
    const css = read("styles.css");
    expect(css).toMatch(/\.gp-grid \{[^}]*grid-template-columns:\s*repeat\(auto-fit, minmax\(min\(100%, \d+px\), 1fr\)\)/);
    expect(css).toMatch(/\.gp-grid > \* \{[^}]*min-width:\s*0/);
  });

  test("the GoPhish connection: its URL, its key and its TLS choice", async () => {
    fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: { configured: true, reachable: false, api_key_set: true,
                                                        verify_tls: true, verify_tls_override: null } } });
    render(<GoPhishSyncPanel tenantId="t1" role="org_admin" />);
    expect(await screen.findByRole("combobox", { name: "TLS certificate verification" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "GoPhish admin URL" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^API key/)).toHaveAttribute("type", "password");
  });
});

describe("Manage's tables", () => {
  test("Campaigns: each Status select names its campaign; the actions column is named", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [CAMPAIGN] } });
    render(<ManageCampaigns tenantId="t1" />);
    expect(await screen.findByRole("combobox", { name: "Status of Invoice lure" })).toHaveValue("running");
    expect(screen.getByRole("columnheader", { name: "Actions" })).toBeInTheDocument();
  });

  test("Employees: \"Mark departed\" is named with its own words and the person's; the actions column is named",
    async () => {
      fakeServer({ [`GET ${M}/employees`]: { body: [PERSON, { ...PERSON, id: "e2", full_name: "Bo Chen", active: false }] } });
      render(<ManageRoster tenantId="t1" />);
      const mark = await screen.findByRole("button", { name: "Mark departed: Ana Lima" });
      expect(mark).toHaveTextContent(/^Mark departed/);
      expect(screen.getByRole("button", { name: "Reactivate: Bo Chen" })).toHaveTextContent(/^Reactivate/);
      expect(screen.getByRole("columnheader", { name: "Actions" })).toBeInTheDocument();
    });
});

describe("a disabled GoPhish action says why, in words a screen reader hears", () => {
  test("a campaign not linked yet: Complete and Delete are described by the row's own words", async () => {
    fakeServer({
      [`GET ${M}/integration/gophish/status`]: { body: { configured: true, reachable: true, base_url: "https://gp.test:3333",
                                              campaign_count: 1, api_key_set: true, verify_tls: true } },
      [`GET ${M}/integration/gophish/campaigns`]: { body: [{ id: 7, name: "Spring test", status: "In progress",
                                                stats: { opened: 1, clicked: 0, submitted: 0 }, linked: false }] },
    });
    render(<GoPhishSyncPanel tenantId="t1" role="org_admin" />);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Campaigns" }));
    const row = (await screen.findByText("Spring test")).closest("tr");
    for (const name of ["Complete", "Delete"]) {
      const button = within(row).getByRole("button", { name });
      expect(button).toBeDisabled();
      expect(button).toHaveAccessibleDescription("Spring test not linked - sync first");   // its row first (A-16)
      expect(button).not.toHaveAttribute("title");
    }
    expect(screen.getAllByRole("columnheader").at(-1)).toHaveAccessibleName("Actions");
  });
});
