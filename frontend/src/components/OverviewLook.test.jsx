// Phase 8, S12: the Overview in the new look. A department's cell names its band in words with a dot (never colour
// alone) and its worst score; a campaign's funnel gives each step as a count and a share of the people targeted;
// and when the trend cannot be read, its panel stays and says so - it no longer vanishes without a word
// (GATE2_PHASE7B 12.3), in the Trends page's own words.
import React from "react";
import { act, render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";
import Overview from "./Overview.jsx";

const D = "/api/v1/tenants/t1/dashboard";
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2,
                  Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1,
                  employees_with_breached_submission: 1, scope: { department: null } };
const DEPT = { department: "Finance", employees: 4, mean_hrs: 52.3, band: "High", mean_susceptibility: 40.2,
               worst_hrs: 80.1 };
const CAMP = { campaign_id: "c1", name: "Invoice lure", tier: 2, vector: "credential_harvest",
               created_at: "2026-11-01T09:00:00", targets: 10, opened: 7, clicked: 4, submitted: 2, downloaded: 0,
               reported: 1, mean_depth: 1.4, seen: 0, department: null };
const POINT = (i, hrs) => ({ date: `2026-11-0${i}`, mean_hrs: hrs, high_or_critical: 3, n: 10 });

function overview({ campaigns = [CAMP], trend = { body: { points: [POINT(1, 40), POINT(2, 42)] } } } = {}) {
  signIn({ role: "org_admin", tenant_id: "t1" });
  fakeServer({ [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [DEPT] },
               [`GET ${D}/campaigns`]: { body: campaigns }, [`GET ${D}/trend`]: trend });
  render(<App />);
  return screen.findByText("Employees scored");
}
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");

describe("a department's cell", () => {
  test("its band in words with a dot, its people and its worst score - no colour of its own on the words", async () => {
    await overview();
    const cell = screen.getByText("Finance").closest(".heat-cell");
    expect(cell).toHaveAttribute("data-band", "High");
    expect(within(cell).getByText("High").closest(".chip")).toHaveClass("band-High");
    expect(within(cell).getByText("4 people")).toBeInTheDocument();
    expect(within(cell).getByText("Worst: 80.1")).toBeInTheDocument();
    expect(within(cell).getByText("52.3")).not.toHaveAttribute("style");
  });
});

test("a department of one person says so (FB1 B1-7: it said \"1 people\")", async () => {
  signIn({ role: "org_admin", tenant_id: "t1" });
  fakeServer({ [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [{ ...DEPT, employees: 1 }] },
               [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: { points: [] } } });
  render(<App />);
  const cell = (await screen.findByText("Finance")).closest(".heat-cell");
  expect(within(cell).getByText("1 person")).toBeInTheDocument();
});

describe("a campaign's funnel", () => {
  test("each step a count and a share of the people targeted", async () => {
    await overview();
    const row = screen.getByText("Invoice lure").closest(".camp");
    for (const step of ["Open: 7 (70%)", "Click: 4 (40%)", "Submit: 2 (20%)", "Reported: 1 (10%)"]) {
      expect(within(row).getByText(step, { exact: false })).toBeInTheDocument();
    }
    for (const svg of row.querySelectorAll("svg")) expect(svg).toHaveAttribute("aria-hidden", "true");
  });

  test("nobody targeted: every share is 0 %, never a division by nothing", async () => {
    await overview({ campaigns: [{ ...CAMP, targets: 0, opened: 0, clicked: 0, submitted: 0, reported: 0 }] });
    const row = screen.getByText("Invoice lure").closest(".camp");
    expect(within(row).getByText("Open: 0 (0%)", { exact: false })).toBeInTheDocument();
    expect(within(row).queryByText(/NaN|Infinity/)).toBeNull();
  });
});

describe("the trend's panel", () => {
  test("a department viewer's is named for the department (S13b - it said Org)", async () => {
    signIn({ role: "dept_viewer", tenant_id: "t1", department_scope: "Finance" });
    fakeServer({ [`GET ${D}/summary`]: { body: { ...SUMMARY, scope: { department: "Finance" } } },
                 [`GET ${D}/departments`]: { body: [DEPT] }, [`GET ${D}/campaigns`]: { body: [] },
                 [`GET ${D}/trend`]: { body: { points: [POINT(1, 40), POINT(2, 42)] } } });
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Finance HRS trend" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Org HRS trend" })).toBeNull();
  });

  test("a trend that cannot be read: the panel stays and says so, in the Trends page's words", async () => {
    await overview({ trend: { status: 500, body: { detail: "The server is busy - try again in a moment." } } });
    expect(await screen.findByRole("heading", { name: "Org HRS trend" })).toBeInTheDocument();
    expect(within(panelOf("Org HRS trend"))
      .getByText("Couldn't load trend: The server is busy - try again in a moment.")).toBeInTheDocument();
    expect(screen.getByText("Invoice lure")).toBeInTheDocument();          // the rest is drawn
  });

  test("a trend that can be read sits beside the bands, in the same column", async () => {
    await overview();
    await screen.findByRole("heading", { name: "Org HRS trend" });
    expect(panelOf("Org HRS trend").parentElement).toBe(panelOf("Risk band distribution").parentElement);
  });
});

// FR1 (the React review's RR5): after a Recompute the overview reads again; a late failure of the reads left behind
// says nothing over the new overview (as People and Trends, N751)
test("a read left behind says nothing when it fails late - the new overview stays", async () => {
  const late = deferred();
  fakeServer({ [`GET ${D}/summary`]: [() => late.promise, { body: SUMMARY }], [`GET ${D}/departments`]: { body: [DEPT] },
               [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: { points: [] } } });
  const { rerender } = render(<Overview tenantId="t1" refreshKey={0} />);
  rerender(<Overview tenantId="t1" refreshKey={1} />);
  expect(await screen.findByText("Employees scored")).toBeInTheDocument();
  late.resolve({ status: 500, body: { detail: "The first read failed." } });
  await act(() => new Promise((resolve) => { setTimeout(resolve, 100); }));
  expect(screen.queryByText(/Couldn't load overview/)).toBeNull();
  expect(screen.getByText("Employees scored")).toBeInTheDocument();
});
