// Phase 8, DATES (N1008; the user's answer 6 of 29 Nov, choice 1): the Overview says the date of each part. The
// tiles, the bands and the heatmap are drawn from the saved scores - "Scores as of <when they were computed>", the
// summary's `scores_as_of` (N1007); the trend is worked out from the events at the moment it is read (backend
// routes_dashboard.py `org_trend`: its newest point is "now") - "Trend as of today". Saved scores more than 3 days
// old bring a short note: Recompute, or - for a person who cannot - ask an administrator. No time from the server
// (null: no saved score is counted; left out: an older server): nothing is said about a date. Only fetch and the
// clock's date are replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const NOW = Date.parse("2026-11-29T12:00:00Z");
const HOUR = 3600_000;
const DAY = 24 * HOUR;
const iso = (ms) => new Date(ms).toISOString();
const AT = "2026-11-28T09:30:00+00:00";           // as the API writes its times
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2,
                  Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1,
                  employees_with_breached_submission: 1, scope: { department: null }, scores_as_of: AT };
const DEPT = { department: "Finance", employees: 4, mean_hrs: 52.3, band: "High", mean_susceptibility: 40.2,
               worst_hrs: 80.1 };
const CAMP = { campaign_id: "c1", name: "Invoice lure", tier: 2, vector: "credential_harvest",
               created_at: "2026-11-01T09:00:00", targets: 10, opened: 7, clicked: 4, submitted: 2, downloaded: 0,
               reported: 1, mean_depth: 1.4, seen: 0, department: null };
const POINT = (i, hrs) => ({ date: `2026-11-2${i}`, mean_hrs: hrs, high_or_critical: 3, n: 10 });
const FAILED = "Couldn't load overview: The server did not answer properly (200) - try again in a moment.";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

function overview(summary = SUMMARY, profile = {}) {
  signIn({ role: "org_admin", tenant_id: "t1", ...profile });
  fakeServer({ [`GET ${D}/summary`]: { body: summary }, [`GET ${D}/departments`]: { body: [DEPT] },
               [`GET ${D}/campaigns`]: { body: [CAMP] },
               [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42)] } } });
  render(<App />);
  return screen.findByText("Employees scored");
}
const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");
const tiles = () => screen.getByText("Employees scored").closest(".tiles");
// the time as the console shows its other times: the viewer's own date and time, medium and short, the time in 24
// hours (time.js; N1138)
const shown = (at) => new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", hourCycle: "h23" })
  .format(new Date(at));
const scoresLines = (scope = document.body) => [...scope.querySelectorAll("p")]
  .filter((p) => p.textContent.startsWith("Scores as of"));
const note = () => screen.queryByText(/^These scores are \d+ days old\./);

describe("the saved scores say when they were computed (N1008)", () => {
  test("under the tiles, at the foot of the bands and of the heatmap - each part says it", async () => {
    await overview();
    for (const [where, scope] of [["the tiles", tiles()], ["the bands", panelOf("Risk band distribution")],
                                  ["the heatmap", panelOf("Department heatmap")]]) {
      const [line, ...more] = scoresLines(scope);
      expect(more, where).toEqual([]);
      expect(line?.textContent, where).toBe(`Scores as of ${shown(AT)}`);
      // the time as written by the server, for whatever reads the page
      expect(line.querySelector("time"), where).toHaveAttribute("dateTime", AT);
      expect(line.querySelector("time"), where).toHaveTextContent(shown(AT));
    }
    expect(scoresLines()).toHaveLength(3);          // nowhere else: not the trend, not the campaigns
  });

  test("the trend says it is as of today - it is worked out from the events when it is read", async () => {
    await overview();
    const trend = panelOf("Org HRS trend");
    expect(within(trend).getByText("Trend as of today")).toBeInTheDocument();
    expect(scoresLines(trend)).toEqual([]);
  });

  test("fresh scores bring no note", async () => {
    await overview({ ...SUMMARY, scores_as_of: iso(NOW - DAY) });
    expect(scoresLines()).toHaveLength(3);
    expect(note()).toBeNull();
  });
});

describe("saved scores more than 3 days old: a short note suggests Recompute (N1008)", () => {
  test.each([
    ["an organisation's administrator", { role: "org_admin" }, "Recompute to count the latest events."],
    ["an operator", { role: "operator" }, "Recompute to count the latest events."],
    ["a department viewer, who cannot recompute", { role: "dept_viewer", department_scope: "Finance" },
     "Ask an administrator to recompute them."],
  ])("%s", async (_, profile, then) => {
    // whole days that have passed: 4 days and 20 hours is "4 days" (never rounded up to 5)
    await overview({ ...SUMMARY, scores_as_of: iso(NOW - 4 * DAY - 20 * HOUR) }, profile);
    expect(note()).toHaveTextContent(`These scores are 4 days old. ${then}`);
    // what the note asks of the person is theirs to do: the Recompute button is there for them, or not
    expect(screen.queryAllByRole("button", { name: "Recompute" })).toHaveLength(profile.role === "dept_viewer" ? 0 : 1);
  });

  // C-5 (the code review): the boundary is exact - with the file's moving clock, a summary drawn even a tick late was
  // over 3 days old (here its answer takes 100 ms, as a loaded machine's may): the clock stands still for it
  test("3 days old to the minute: no note yet - however long the answer takes", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(NOW);
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer({ [`GET ${D}/summary`]: async () => {
      await new Promise((resolve) => { setTimeout(resolve, 100); });
      return { body: { ...SUMMARY, scores_as_of: iso(NOW - 3 * DAY) } };
    }, [`GET ${D}/departments`]: { body: [DEPT] }, [`GET ${D}/campaigns`]: { body: [CAMP] },
    [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42)] } } });
    render(<App />);
    await screen.findByText("Employees scored");
    expect(note()).toBeNull();
  });

  test("a minute over 3 days: the note, with the whole days", async () => {
    await overview({ ...SUMMARY, scores_as_of: iso(NOW - 3 * DAY - 60_000) });
    expect(note()).toHaveTextContent("These scores are 3 days old. Recompute to count the latest events.");
  });

  test("a time ahead of this browser's clock is no age: no note, the time is shown", async () => {
    const ahead = iso(NOW + 2 * HOUR);
    await overview({ ...SUMMARY, scores_as_of: ahead });
    expect(note()).toBeNull();
    expect(scoresLines()[0]).toHaveTextContent(`Scores as of ${shown(ahead)}`);
  });
});

describe("no time to say: nothing is said about a date", () => {
  test.each([
    ["null - no saved score is counted", { ...SUMMARY, scored: 0, scores_as_of: null }],
    ["left out - an older server", without(SUMMARY, "scores_as_of")],
  ])("%s", async (_, summary) => {
    await overview(summary);
    expect(scoresLines()).toEqual([]);
    expect(document.body.textContent).not.toMatch(/Scores as of/);
    expect(note()).toBeNull();
    // the trend's own line does not depend on the saved scores
    expect(within(panelOf("Org HRS trend")).getByText("Trend as of today")).toBeInTheDocument();
  });
});

describe("a time of another shape is a failed read (the summary's check, K2's rule)", () => {
  test.each([
    ["a number", 1764400000],
    ["a text that is no time", "yesterday"],
    ["an empty text", ""],
    ["an object", { at: AT }],
    ["true", true],
  ])("%s", async (_, value) => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer({ [`GET ${D}/summary`]: { body: { ...SUMMARY, scores_as_of: value } },
                 [`GET ${D}/departments`]: { body: [DEPT] }, [`GET ${D}/campaigns`]: { body: [CAMP] },
                 [`GET ${D}/trend`]: { body: { points: [] } } });
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<App />);
    expect(await screen.findByText(FAILED)).toBeInTheDocument();
  });
});
