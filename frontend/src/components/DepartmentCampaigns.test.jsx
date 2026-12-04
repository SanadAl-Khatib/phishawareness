// Phase 8, N1139 (the user, 30 Nov): a department viewer is served only the campaigns that reached their people (the
// server's `dashboard/campaigns`, and `summary.campaigns` counts the same; a department no campaign reached gets `[]`
// and 0). What the Overview says must be true of that list: its campaigns panel, empty, says that no campaign has
// reached their department - "No campaigns." read as the organisation's; the tiles' count is written as a count
// ("1 campaign"). Every other role reads the organisation's list, as before.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const SUMMARY = (department, campaigns) => ({ employees: 4, scored: 4, campaigns, band_distribution: { Low: 2,
  Moderate: 1, High: 1, Critical: 0 }, mean_hrs: 41.5, max_hrs: 70.2, mean_susceptibility: 37.1,
  employees_with_breached_submission: 0, scope: { department }, scores_as_of: new Date().toISOString() });
const CAMP = { campaign_id: "c1", name: "Invoice lure", vector: "credential_harvest", tier: 2, targets: 4,
  mean_depth: 1, opened: 3, clicked: 2, submitted: 0, reported: 1, seen: 0, department: null };
const VIEWER = { role: "dept_viewer", tenant_id: "t1", email: "di@example.test", department_scope: "Finance" };
const ADMIN = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

async function overview(profile, summary, campaigns) {
  window.history.replaceState(null, "", "/#/overview");
  signIn(profile);
  fakeServer({ [`GET ${D}/summary`]: { body: summary }, [`GET ${D}/departments`]: { body: [] },
               [`GET ${D}/campaigns`]: { body: campaigns }, [`GET ${D}/trend`]: { body: { points: [] } },
               [`GET ${D}/employees`]: NOT_HERE, "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  await screen.findByText("Employees scored");
}
const panel = () => screen.getByRole("heading", { name: "Campaigns" }).closest(".panel");
const scoredLine = () => screen.getByText("Employees scored", { selector: ".label" }).closest(".stat")
  .querySelector(".sub");

describe("a department viewer's campaigns are their own (N1139)", () => {
  test("none reached their department: the panel says so - not that there are no campaigns", async () => {
    await overview(VIEWER, SUMMARY("Finance", 0), []);
    await waitFor(() => expect(within(panel()).getByText("No campaign has reached your department yet."))
      .toBeInTheDocument());
    expect(within(panel()).queryByText("No campaigns.")).toBeNull();
    expect(scoredLine()).toHaveTextContent(/^0 campaigns$/);
  });

  test("an organisation's administrator with none: \"No campaigns.\", as before", async () => {
    await overview(ADMIN, SUMMARY(null, 0), []);
    await waitFor(() => expect(within(panel()).getByText("No campaigns.")).toBeInTheDocument());
    expect(within(panel()).queryByText(/your department/)).toBeNull();
  });

  test("one campaign is written as one: \"1 campaign\"", async () => {
    await overview(VIEWER, SUMMARY("Finance", 1), [CAMP]);
    await waitFor(() => expect(within(panel()).getByText("Invoice lure")).toBeInTheDocument());
    expect(scoredLine()).toHaveTextContent(/^1 campaign$/);
  });

  test("more are written as many: \"2 campaigns\"", async () => {
    await overview(ADMIN, SUMMARY(null, 2), [CAMP]);
    expect(scoredLine()).toHaveTextContent(/^2 campaigns$/);
  });
});
