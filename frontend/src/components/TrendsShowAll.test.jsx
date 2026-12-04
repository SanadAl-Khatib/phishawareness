// Phase 8's fix round, R-5: Trends' "Show all" is for the range it was pressed on. Another range - pressed, or the
// address's - starts again from its latest periods, and so does that range when it comes back: the range "Show all"
// was pressed on was kept, and coming back to it showed the whole table again. While the range stays on show, "Show
// all" stays - a refresh of the same range keeps it. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";
import Trends from "./Trends.jsx";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const points = (n) => Array.from({ length: n }, (_, i) => ({
  date: `2026-01-${String(i + 1).padStart(2, "0")}`, mean_hrs: 50 - i * 0.5, high_or_critical: 3, n: 40 }));
const TRENDS = { [`GET ${D}/trend`]: (request) => ({ body: { points: points(Number(request.query.get("weeks"))) } }) };
const range = (w) => screen.getByRole("button", { name: `${w} weeks` });
const rows = () => document.querySelectorAll(".trend-table tbody tr").length;
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };

beforeEach(() => window.history.pushState(null, "", "/"));

describe("\"Show all\" is for the range it was pressed on - and only while it is on show (R-5)", () => {
  test("another range pressed, then this one again: its latest periods again", async () => {
    fakeServer(TRENDS);
    render(<Trends tenantId="t1" refreshKey={0} />);
    const user = userEvent.setup();
    await user.click(range(26));
    await user.click(await screen.findByRole("button", { name: "Show all 26 weeks" }));
    expect(rows()).toBe(26);
    await user.click(range(12));
    expect(await screen.findByRole("button", { name: "Show all 12 weeks" })).toBeInTheDocument();
    await user.click(range(26));
    expect(await screen.findByRole("button", { name: "Show all 26 weeks" })).toBeInTheDocument();
    expect(rows()).toBe(8);
  });

  test("... and the same when the address changes the range", async () => {
    window.history.replaceState(null, "", "/#/trends?weeks=26");
    signIn(ANA);
    fakeServer({ ...TRENDS, ...Object.fromEntries(["summary", "departments", "campaigns", "employees"].map(
      (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Show all 26 weeks" }));
    expect(rows()).toBe(26);
    await act(async () => { window.location.hash = "#/trends?weeks=12"; });
    expect(await screen.findByRole("button", { name: "Show all 12 weeks" })).toBeInTheDocument();
    await act(async () => { window.location.hash = "#/trends?weeks=26"; });
    await waitFor(() => expect(range(26)).toHaveAttribute("aria-pressed", "true"));
    expect(await screen.findByRole("button", { name: "Show all 26 weeks" })).toBeInTheDocument();
    expect(rows()).toBe(8);
  });

  test("the range left as it is - read again by a refresh - keeps it", async () => {
    const server = fakeServer(TRENDS);
    const { rerender } = render(<Trends tenantId="t1" refreshKey={0} settings={{ weeks: "26" }} onSettings={() => {}} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Show all 26 weeks" }));
    rerender(<Trends tenantId="t1" refreshKey={1} settings={{ weeks: "26" }} onSettings={() => {}} />);
    await waitFor(() => expect(server.sent(`GET ${D}/trend`)).toHaveLength(2));
    expect(await screen.findByRole("button", { name: "Show the latest 8 only" })).toBeInTheDocument();
    expect(rows()).toBe(26);
  });
});
