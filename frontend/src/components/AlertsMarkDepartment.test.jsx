// Phase 8, N1511 - the cure of the security re-review's S-1 (the manager's call; it changes N1404's contract on both
// sides). The campaigns read says, on each campaign, the department whose people its figures count - `department`:
// text, or null for the whole organisation (the server's `served_department` for the caller). Campaign alerts' mark
// sends it back ONCE, as the read gave it; the server stores the mark only while the account is still served that
// department - so a tab that read before its viewer was moved to another department can no longer mark the new
// department's campaigns with the old one's figures. The read's `department` is checked as every field the console
// reads: text or null, and one for the whole read - another shape is a failed read (N1700, N1701). Only fetch is
// replaced (src/test/server.js).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const MARK = `POST ${D}/campaigns/seen`;
const FAILED = "Couldn't load overview: The server did not answer properly (200) - try again in a moment.";
const ALERTS_FAILED = "Couldn't load campaigns: The server did not answer properly (200) - try again in a moment.";
const SUMMARY = (department) => ({ employees: 4, scored: 4, campaigns: 2, band_distribution: { Low: 2, Moderate: 1,
  High: 1, Critical: 0 }, mean_hrs: 41.5, max_hrs: 70.2, mean_susceptibility: 37.1,
  employees_with_breached_submission: 1, scope: { department }, scores_as_of: new Date().toISOString() });
const CAMP = (id, submitted, department) => ({ campaign_id: id, name: `Campaign ${id}`, vector: "credential_harvest",
  tier: 2, targets: 4, mean_depth: 1, opened: 3, clicked: 2, submitted, reported: 0, seen: 0, department });
const VIEWER = { role: "dept_viewer", tenant_id: "t1", email: "di@example.test" };
const ADMIN = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });

async function console_(profile, campaigns) {
  window.history.replaceState(null, "", "/#/overview");
  signIn(profile);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({
    [`GET ${D}/summary`]: { body: SUMMARY(profile.department_scope ?? null) }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: campaigns }, [`GET ${D}/trend`]: { body: { points: [] } },
    [MARK]: { body: { status: "seen" } } });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the read says the department its figures count: text or null, one for the whole read (N1511)", () => {
  test.each([
    ["a number", (c) => ({ ...c, department: 3 })],
    ["an object", (c) => ({ ...c, department: { name: "Sales" } })],
    ["a list", (c) => ({ ...c, department: ["Sales"] })],
    ["a yes or no", (c) => ({ ...c, department: false })],
    ["left out", (c) => without(c, "department")],
  ])("a campaign's department %s is another shape - a failed read: the Overview and the alerts say so (N1700)",
    async (_, broken) => {
      const { user } = await console_(ADMIN, [broken(CAMP("c1", 2, null))]);        // one: nothing to disagree with
      expect(await screen.findByText(FAILED)).toBeInTheDocument();
      await user.click(bell());
      expect(await within(region()).findByText(ALERTS_FAILED)).toBeInTheDocument();
    });

  test.each([
    ["a department and the whole organisation", ["Sales", null]],
    ["the whole organisation and a department", [null, "Sales"]],
    ["two departments", ["Sales", "Finance"]],
  ])("campaigns that do not agree on it (%s) are another shape - a failed read (N1701)", async (_, [one, other]) => {
    const { user } = await console_(ADMIN, [CAMP("c1", 2, one), CAMP("c2", 1, other)]);
    expect(await screen.findByText(FAILED)).toBeInTheDocument();
    await user.click(bell());
    expect(await within(region()).findByText(ALERTS_FAILED)).toBeInTheDocument();
  });

  test.each([
    ["a department", { ...VIEWER, department_scope: "Sales" }, "Sales"],
    ["the whole organisation (null)", ADMIN, null],
  ])("%s is taken: the panel and the count drawn", async (_, profile, department) => {
    await console_(profile, [CAMP("c1", 2, department), CAMP("c2", 1, department)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    expect(screen.getByText("Campaign c1")).toBeInTheDocument();
    expect(screen.queryByText(FAILED)).toBeNull();
  });
});

describe("the mark sends the read's department back, once (N1511)", () => {
  test("the whole organisation's read: the mark carries department null - said, never left out", async () => {
    const { server, user } = await console_(ADMIN, [CAMP("c1", 2, null), CAMP("c2", 1, null)]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(server.sent(MARK)[0].json()).toEqual({ campaigns: [{ campaign_id: "c1", submitted: 2 },
                                                              { campaign_id: "c2", submitted: 1 }], department: null });
    expect(Object.keys(server.sent(MARK)[0].json())).toEqual(["campaigns", "department"]);
  });

  test("a department viewer's read: its department, as the read gave it - not the one the profile says now (the "
    + "viewer moved since that read: S-1's order - the server then stores nothing)", async () => {
    const { server, user } = await console_({ ...VIEWER, department_scope: "Sales" },
                                            [CAMP("c1", 2, "Finance"), CAMP("c2", 0, "Finance")]);
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(server.sent(MARK)[0].json()).toEqual({ campaigns: [{ campaign_id: "c1", submitted: 2 }],
                                                  department: "Finance" });
  });
});
