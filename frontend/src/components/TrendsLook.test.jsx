// Phase 8, S13: the Trends page in the new look - where the organisation's mean HRS stands now and how it moved, in
// numbers and in words; one chart with the mean as a line on its own scale and the people at High or Critical as
// bars, told in one sentence (the table under it carries every value); the period table, its latest eight first and
// all on request, in a scroll box a keyboard can reach; the range as pressed buttons that stay while a range is read.
// Every value drawn is checked first: a point without its people counted is a failed read (K2's rule).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { expectAccessible } from "../test/axe.js";
import { deferred, fakeServer } from "../test/server.js";
import Trends from "./Trends.jsx";

const TREND = "GET /api/v1/tenants/t1/dashboard/trend";
const points = Array.from({ length: 12 }, (_, i) => ({
  date: `2026-01-${String(i + 1).padStart(2, "0")}`, mean_hrs: 50 - i * 0.5, high_or_critical: 8 - Math.floor(i / 2),
  n: 40,
}));
const series = (means, latest = {}) => means.map((mean_hrs, i) => ({
  date: `2026-02-${String(i + 1).padStart(2, "0")}`, mean_hrs, high_or_critical: 2, n: 30,
  ...(i === means.length - 1 ? latest : {}),
}));
const dayOf = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric" });

function trends(answer = { body: { points } }) {
  const server = fakeServer({ [TREND]: answer });
  const { container } = render(<main><Trends tenantId="t1" refreshKey={0} /></main>);
  return { server, container, user: userEvent.setup() };
}
const drawn = () => screen.findByText("Mean HRS now");

describe("the Trends page", () => {
  test("where the mean stands now and how it moved, in numbers and in words", async () => {
    trends();
    expect(await screen.findByRole("heading", { name: "Risk trend - organisation" })).toBeInTheDocument();
    const now = (await drawn()).closest(".trend-now");
    expect(within(now).getByText("44.5")).toBeInTheDocument();
    expect(within(now).getByText("out of 100")).toHaveClass("sr-only");               // "/100" is read in words
    expect(within(now).getByText("Moderate").closest(".chip")).toHaveClass("band-Moderate");
    expect(within(now).getByText("40 people scored - 3 at High or Critical")).toBeInTheDocument();
    const moved = screen.getByText(`Since ${dayOf("2026-01-01")}`).closest(".trend-change");
    expect(within(moved).getByText("−5.5 pts")).toHaveClass("better");
    expect(within(moved).getByText("Lower risk")).toBeInTheDocument();
  });

  test.each([
    ["a rising mean", [40, 41.5], "+1.5 pts", "worse", "Higher risk", "up 1.5 points"],
    ["a mean that holds", [40, 40], "No change", "steady", "Holding steady", "unchanged"],
  ])("%s says so in numbers, in words and in the chart's sentence", async (_, means, value, how, words, moved) => {
    trends({ body: { points: series(means) } });
    const change = (await screen.findByText(value)).closest(".trend-change");
    expect(within(change).getByText(value)).toHaveClass(how);
    expect(within(change).getByText(words)).toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAccessibleName(
      `Organisation mean HRS ${means[1].toFixed(1)} out of 100, ${moved} since ${dayOf("2026-02-01")}, `
      + "with 2 people at High or Critical. Every period's values are in the table below.");
  });

  test("one person is a person", async () => {
    trends({ body: { points: series([30, 31], { n: 1, high_or_critical: 1 }) } });
    expect(await screen.findByText("1 person scored - 1 at High or Critical")).toBeInTheDocument();
    expect(screen.getByRole("img").getAttribute("aria-label")).toMatch(/, with 1 person at High or Critical\. /);
  });

  test("the chart says in a sentence what it shows; its drawing is hidden from screen readers", async () => {
    trends();
    const chart = await screen.findByRole("img", { name: /^Organisation mean HRS 44\.5 out of 100, down 5\.5 points since .+, with 3 people at High or Critical\. Every period's values are in the table below\.$/ });
    const svgs = chart.querySelectorAll("svg");
    expect(svgs.length).toBeGreaterThan(0);
    for (const svg of svgs) expect(svg).toHaveAttribute("aria-hidden", "true");
  });

  test("the line has its own scale in round steps; the bars count from nought; the dates thin out", async () => {
    const { container } = trends();
    await drawn();
    const texts = (selector) => [...container.querySelectorAll(selector)].map((el) => el.textContent);
    expect(texts(".tr-axis-left span")).toEqual(["40", "45", "50", "55"]);   // 44.5-50 with room - never 0-100
    expect(texts(".tr-axis-right span")).toEqual(["8", "4", "0"]);
    // twelve dates: every other one, counted back from the latest; a phone hides every other of those (.thin)
    expect(texts(".tr-xlabel")).toEqual(["2026-01-02", "2026-01-04", "2026-01-06", "2026-01-08", "2026-01-10",
      "2026-01-12"].map(dayOf));
    expect(texts(".tr-xlabel.thin")).toEqual(["2026-01-02", "2026-01-06", "2026-01-10"].map(dayOf));
  });

  test("the period table: the latest eight first, all on request, in a scroll box a keyboard can reach", async () => {
    const { user } = trends();
    const box = await screen.findByRole("region", { name: "Period detail" });
    expect(box).toHaveAttribute("tabindex", "0");
    expect(screen.getByText("The latest 8 of 12 weeks, oldest first")).toBeInTheDocument();
    const table = within(box).getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(9);              // the header and the latest eight
    await user.click(screen.getByRole("button", { name: "Show all 12 weeks" }));
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(13);
    expect(screen.getByText("All 12 weeks, oldest first")).toBeInTheDocument();
    // the first period has nothing to change from; a fall is signed, its triangle hidden from screen readers
    expect(within(rows[1]).getByText("No earlier period")).toHaveClass("sr-only");
    const fell = within(rows[2]).getAllByRole("cell").at(-1);
    expect(fell).toHaveTextContent("▼ −0.5");
    expect(within(fell).getByText("▼", { exact: false })).toHaveAttribute("aria-hidden", "true");
    expect(within(rows[12]).getByRole("rowheader")).toHaveTextContent("2026-01-12 latest");
    await user.click(screen.getByRole("button", { name: "Show the latest 8 only" }));
    expect(within(table).getAllByRole("row")).toHaveLength(9);
  });

  test("eight weeks or fewer: all of them, and nothing to show more", async () => {
    trends({ body: { points: points.slice(0, 8) } });
    expect(await screen.findByText("All 8 weeks, oldest first")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Show / })).toBeNull();
  });

  test("the range: pressed buttons that stay while the range is read - the one pressed keeps the focus", async () => {
    const { server, user } = trends();
    expect(await screen.findByRole("button", { name: "8 weeks" })).toHaveAttribute("aria-pressed", "true");
    await drawn();
    await user.click(screen.getByRole("button", { name: "Show all 12 weeks" }));
    await user.click(screen.getByRole("button", { name: "12 weeks" }));
    expect(screen.getByRole("button", { name: "12 weeks" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "8 weeks" })).toHaveAttribute("aria-pressed", "false");
    await waitFor(() => expect(server.sent(TREND).at(-1).query.get("weeks")).toBe("12"));
    await drawn();
    expect(screen.getByRole("button", { name: "12 weeks" })).toHaveFocus();
    // a new range starts again from its latest eight
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(9);
  });

  test("a range left behind says nothing when its answer comes late - the range chosen stays drawn", async () => {
    const late = deferred();
    const { user } = trends((request) => (request.query.get("weeks") === "8" ? late.promise : { body: { points } }));
    await user.click(await screen.findByRole("button", { name: "12 weeks" }));
    await drawn();
    late.resolve({ status: 500, body: { detail: "The eight weeks failed." } });
    await act(() => new Promise((resolve) => { setTimeout(resolve, 100); }));
    expect(screen.queryByText(/Couldn't load trend/)).toBeNull();
    expect(screen.getByText("Mean HRS now")).toBeInTheDocument();
  });

  test("nobody scored is not a mean of nought - the page says so", async () => {
    trends({ body: { points: series([0, 0], { n: 0, high_or_critical: 0 }).map((p) => ({ ...p, n: 0 })) } });
    expect(await screen.findByText("No one is scored here yet.")).toBeInTheDocument();
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByText("Mean HRS now")).toBeNull();
  });

  test("a point without its people counted is a failed read - the page says so in its own words", async () => {
    trends({ body: { points: points.map(({ n, ...p }) => p) } });
    expect(await screen.findByText(
      "Couldn't load trend: The server did not answer properly (200) - try again in a moment.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "8 weeks" })).toBeInTheDocument();       // another range can be tried
  });

  test("the drawn page passes the accessibility check", async () => {
    const { container, user } = trends();
    await drawn();
    await user.click(screen.getByRole("button", { name: "Show all 12 weeks" }));
    await expectAccessible(container);
  });

  test("its file names no colour of its own - every colour is a token", () => {
    const source = readFileSync(join(process.cwd(), "src", "components", "Trends.jsx"), "utf-8");   // run from frontend/
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,6}\b/);
    expect(source).not.toMatch(/var\(--[a-z-]+,/);
  });
});
