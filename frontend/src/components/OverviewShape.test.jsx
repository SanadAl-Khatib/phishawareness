import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

// The overview's reads are checked for what the overview draws from (the user's Gate 2 answer K2; N907), as the
// newer screens' are (FX47, FX90, FX106): an answer of another shape is a FAILED READ - the overview says its own
// "Couldn't load overview: ..." (summary, departments and campaigns are one read there), the trend's panel says
// "Couldn't load trend: ..." (Phase 8, S12 - it was left out without a word), as the Trends page says - never the safety-net
// card. Every answer the backend gives is drawn as before (backend routes_dashboard.py: an organisation with no
// data yet, a department viewer's, the sample). Only fetch is replaced (src/test/server.js).
const D = "/api/v1/tenants/t1/dashboard";
const FAILED = "Couldn't load overview: The server did not answer properly (200) - try again in a moment.";
const TREND_FAILED = "Couldn't load trend: The server did not answer properly (200) - try again in a moment.";
const CARD = "This page could not be shown";
const NOTHING_YET = { employees: 0, scored: 0, campaigns: 0,
                      band_distribution: { Low: 0, Moderate: 0, High: 0, Critical: 0 }, mean_hrs: 0, max_hrs: 0,
                      mean_susceptibility: 0, employees_with_breached_submission: 0, scope: { department: null } };
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2,
                  Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1,
                  employees_with_breached_submission: 1, scope: { department: null } };
const DEPT = { department: "Finance", employees: 4, mean_hrs: 52.3, band: "High", mean_susceptibility: 40.2,
               worst_hrs: 80.1 };
const CAMP = { campaign_id: "c1", name: "Invoice lure", tier: 2, vector: "credential_harvest",
               created_at: "2026-11-01T09:00:00", targets: 10, opened: 7, clicked: 4, submitted: 2, downloaded: 0,
               reported: 1, mean_depth: 1.4, seen: 0, department: null };
const POINT = (i, hrs) => ({ date: `2026-11-0${i}`, mean_hrs: hrs, high_or_critical: 3, n: 10 });
const TREND = { points: [POINT(1, 40), POINT(2, 42.5), POINT(3, 41.5)] };

function overview(answers = {}, profile = {}) {
  signIn({ email: "ana@example.test", ...profile });
  const said = vi.spyOn(console, "error").mockImplementation(() => {});
  const server = fakeServer({
    [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [DEPT] },
    [`GET ${D}/campaigns`]: { body: [CAMP] }, [`GET ${D}/trend`]: { body: TREND },
    ...Object.fromEntries(Object.entries(answers).map(([read, body]) => [`GET ${D}/${read}`, { body }])),
  });
  render(<App />);
  return { server, said };
}
const drawn = () => screen.findByText("Employees scored");

describe("what the backend sends is drawn as before (K2, N907)", () => {
  test("an organisation with no data yet: zeros, no departments, no campaigns, no trend to plot", async () => {
    overview({ summary: NOTHING_YET, departments: [], campaigns: [], trend: { points: [] } });
    await drawn();
    expect(screen.getByText("No department data.")).toBeInTheDocument();
    expect(screen.getByText("No campaigns.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Org HRS trend" })).toBeNull();
    expect(screen.queryByText(/Couldn't load/)).toBeNull();
  });

  test("the sample: every part drawn - the stats, the bands, a department, a campaign, the trend", async () => {
    overview();
    await drawn();
    expect(screen.getByText("41.5")).toBeInTheDocument();
    expect(screen.getByText("Finance")).toBeInTheDocument();
    expect(screen.getByText("Invoice lure")).toBeInTheDocument();
    expect(screen.getByText(/credential harvest - 10 targeted/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Org HRS trend" })).toBeInTheDocument();
    expect(screen.queryByText(/Couldn't load/)).toBeNull();
  });

  test("a department viewer's: its department named in the bands' panel", async () => {
    overview({ summary: { ...SUMMARY, scope: { department: "Finance" } } },
             { role: "dept_viewer", department_scope: "Finance" });
    await drawn();
    const panel = screen.getByRole("heading", { name: "Risk band distribution" }).closest(".panel");
    expect(within(panel).getByText("Finance")).toBeInTheDocument();
  });

  test("the bands' counts and the scope may be left out: drawn as nothing", async () => {
    overview({ summary: { ...SUMMARY, band_distribution: { Low: 4 }, scope: null } });
    await drawn();
    expect(screen.getByText("whole org")).toBeInTheDocument();
  });
});

const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
// [what, the read, its answer] - each of another shape than the overview draws from
const BROKEN = [
  ["the summary a list", "summary", [SUMMARY]],
  ["the summary a text", "summary", "summary"],
  ["the mean HRS an object", "summary", { ...SUMMARY, mean_hrs: { value: 41 } }],
  ["the mean HRS a text", "summary", { ...SUMMARY, mean_hrs: "41.5" }],
  ["the peak missing", "summary", without(SUMMARY, "max_hrs")],
  ["the people scored null", "summary", { ...SUMMARY, scored: null }],
  ["the campaigns' count a text", "summary", { ...SUMMARY, campaigns: "2" }],
  ["the susceptibility an object", "summary", { ...SUMMARY, mean_susceptibility: {} }],
  ["the breached count missing", "summary", without(SUMMARY, "employees_with_breached_submission")],
  ["the bands a list", "summary", { ...SUMMARY, band_distribution: [4, 3, 2, 1] }],
  ["a band's count an object", "summary", { ...SUMMARY, band_distribution: { Low: { n: 4 } } }],
  ["the scope a text", "summary", { ...SUMMARY, scope: "Finance" }],
  ["the scope's department an object", "summary", { ...SUMMARY, scope: { department: { name: "Finance" } } }],
  ["the departments no list", "departments", { Finance: DEPT }],
  ["one department, not in a list", "departments", DEPT],
  ["a department null", "departments", [null]],
  ["a department's name an object", "departments", [{ ...DEPT, department: { name: "Finance" } }]],
  ["a department's band a number", "departments", [{ ...DEPT, band: 3 }]],
  ["a department's people a text", "departments", [{ ...DEPT, employees: "4" }]],
  ["a department's worst HRS missing", "departments", [without(DEPT, "worst_hrs")]],
  ["a department's mean HRS an object", "departments", [{ ...DEPT, mean_hrs: {} }]],
  ["the campaigns no list", "campaigns", "c1"],
  ["one campaign, not in a list", "campaigns", CAMP],
  ["a campaign null", "campaigns", [null]],
  ["a campaign's vector null", "campaigns", [{ ...CAMP, vector: null }]],
  ["a campaign's name an object", "campaigns", [{ ...CAMP, name: { text: "Invoice lure" } }]],
  ["a campaign's id a number", "campaigns", [{ ...CAMP, campaign_id: 1 }]],
  ["a campaign's tier a text", "campaigns", [{ ...CAMP, tier: "2" }]],
  ["a campaign's targets missing", "campaigns", [without(CAMP, "targets")]],
  ["a campaign's depth an object", "campaigns", [{ ...CAMP, mean_depth: {} }]],
  ["a campaign's opened a text", "campaigns", [{ ...CAMP, opened: "7" }]],
  ["a campaign's clicked null", "campaigns", [{ ...CAMP, clicked: null }]],
  ["a campaign's submitted missing", "campaigns", [without(CAMP, "submitted")]],
  ["a campaign's reported a text", "campaigns", [{ ...CAMP, reported: "1" }]],
];

describe("an answer of another shape is a failed read, never the card (K2, N907)", () => {
  test.each(BROKEN)("%s: the overview says it could not load", async (_, read, body) => {
    overview({ [read]: body });
    expect(await screen.findByText(FAILED)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();       // the rest of the console
  });

  test.each([
    ["the trend no object", "points"],
    ["its points no list", { points: "three" }],
    ["a point null", { points: [POINT(1, 40), null] }],
    ["a point's mean an object", { points: [POINT(1, 40), { ...POINT(2, 42), mean_hrs: {} }] }],
    ["a point's count of High / Critical a text", { points: [POINT(1, 40), { ...POINT(2, 42), high_or_critical: "3" }] }],
    ["a point's date missing", { points: [POINT(1, 40), without(POINT(2, 42), "date")] }],
    ["a point's people not counted", { points: [POINT(1, 40), without(POINT(2, 42), "n")] }],      // S13
  ])("%s: the trend's panel says it could not be read - the rest is drawn", async (_, body) => {
    overview({ trend: body });
    await drawn();
    expect(screen.getByText("Invoice lure")).toBeInTheDocument();
    // was: the panel left out without a word (GATE2_PHASE7B 12.3) - now it stays and says so (Phase 8, S12)
    expect(await screen.findByText(TREND_FAILED)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Org HRS trend" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
  });

  test.each([
    ["a point's date missing", { points: [POINT(1, 40), without(POINT(2, 42), "date")] }],
    ["a point null", { points: [POINT(1, 40), null] }],
    ["its points no list", { points: "three" }],
  ])("the Trends page says its own failed read for a trend of another shape: %s", async (_, trend) => {
    overview({ trend });
    await drawn();
    await userEvent.setup().click(screen.getByRole("link", { name: "Trends" }));
    expect(await screen.findByText(TREND_FAILED)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CARD })).toBeNull();
  });
});
