// Phase 8, O4: the management lists' answers are checked for what each list draws (K2's rule, as the overview's and
// People's): an answer of another shape is a failed read - said in the list's own error line, with "Try again" -
// never a page the console cannot draw (backend schemas.py CampaignOut, EmployeeOut, UserOut, ServiceTokenOut).
import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import ManageUsers from "./ManageUsers.jsx";
import ServiceTokensPanel from "./integration/ServiceTokensPanel.jsx";

const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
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

const LISTS = [
  ["campaigns", `GET ${M}/campaigns`, () => <ManageCampaigns tenantId="t1" />, CAMPAIGN, "Invoice lure", [
    ["not a list", { campaigns: [] }],
    ["a row null", [CAMPAIGN, null]],
    ["a name an object", [{ ...CAMPAIGN, name: {} }]],
    ["its vector missing", [{ ...CAMPAIGN, attack_vector: undefined }]],
    ["its tier a text", [{ ...CAMPAIGN, tier: "2" }]],
    ["its notice a number", [{ ...CAMPAIGN, notice: 3 }]],
  ]],
  ["employees", `GET ${M}/employees`, () => <ManageRoster tenantId="t1" />, PERSON, "Ana Lima", [
    ["not a list", { employees: [] }],
    ["a name an object", [{ ...PERSON, full_name: { first: "Ana" } }]],
    ["its email missing", [{ ...PERSON, email: undefined }]],
    ["its role a number", [{ ...PERSON, seniority_level: 2 }]],
    ["active a text", [{ ...PERSON, active: "yes" }]],
  ]],
  ["users", `GET ${M}/users`, () => <ManageUsers tenantId="t1" currentEmail="admin@example.test" role="org_admin" />,
    USER, "op@example.test", [
      ["not a list", { users: [] }],
      ["an email an object", [{ ...USER, email: {} }]],
      ["its role missing", [{ ...USER, role: undefined }]],
      ["its two-step a text", [{ ...USER, two_step: "yes" }]],
      ["its department a number", [{ ...USER, department_scope: 1 }]],
    ]],
  ["service tokens", `GET ${M}/service-tokens`, () => <ServiceTokensPanel tenantId="t1" />, TOKEN, "Nightly import", [
    ["not a list", { tokens: [] }],
    ["its scopes no list", [{ ...TOKEN, scopes: "events:write" }]],
    ["an end that is no time", [{ ...TOKEN, expires_at: "soon" }]],
    ["its last use a number", [{ ...TOKEN, last_used_at: 5 }]],
    ["its status missing", [{ ...TOKEN, status: undefined }]],
  ]],
];

describe.each(LISTS)("the %s list", (_, read, view, good, shown, broken) => {
  test("an answer of its shape is drawn", async () => {
    fakeServer({ [read]: { body: [good] } });
    render(view());
    expect(await screen.findByText(shown)).toBeInTheDocument();
  });

  test.each(broken)("an answer of another shape is a failed read, with a way to try again: %s", async (__, body) => {
    fakeServer({ [read]: [{ body }, { body: [good] }] });
    render(view());
    expect(await screen.findByText(NOT_PROPER)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText(shown)).toBeInTheDocument();
  });
});
