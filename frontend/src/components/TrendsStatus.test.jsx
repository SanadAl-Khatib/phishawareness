// Phase 8, X6 (N1019 - the re-review RX of FR1, RA6 on Trends): what the trend's status region says.
// (a) A read refused because the network is outside the countries the organisation trusts is said ONCE: the status
//     says "Couldn't load trend." and the shell's alert says why - not the same sentence twice.
// (b) A read that succeeds says the range now on screen, in the range buttons' own words - "Computing trend..." is
//     never the last thing said. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, sections, signIn } from "../test/server.js";
import Trends from "./Trends.jsx";

const TREND = "GET /api/v1/tenants/t1/dashboard/trend";
const points = (n) => Array.from({ length: n }, (_, i) => ({
  date: `2026-01-${String(i + 1).padStart(2, "0")}`, mean_hrs: 50 - i * 0.5, high_or_critical: 3, n: 40 }));
const OUTSIDE = "This network is outside the countries your organisation trusts. An administrator must approve it. "
  + "Your administrators have been told.";

describe("a range read that succeeds says the range on screen (X6 b)", () => {
  test("first the eight weeks, then the twelve the person chose - never \"Computing trend...\" last", async () => {
    fakeServer({ [TREND]: (request) => ({ body: { points: points(Number(request.query.get("weeks"))) } }) });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    const user = userEvent.setup();
    const status = screen.getByRole("status");
    await waitFor(() => expect(status).toHaveTextContent(/^Showing 8 weeks\.$/));
    await user.click(screen.getByRole("button", { name: "12 weeks" }));
    await waitFor(() => expect(status).toHaveTextContent(/^Showing 12 weeks\.$/));
    expect(screen.getByText("Mean HRS now")).toBeInTheDocument();          // drawn: the words say what is shown
  });

  test("not enough history and nobody scored keep their own words", async () => {
    fakeServer({ [TREND]: { body: { points: points(1) } } });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    await waitFor(() => expect(screen.getByRole("status"))
      .toHaveTextContent(/^Not enough history to plot a trend yet\.$/));
  });
});

describe("a read refused as outside the trusted countries is said once (X6 a)", () => {
  test("the status says it could not load; the shell's alert says why", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
      [TREND]: { status: 401, body: { detail: OUTSIDE, code: "outside_country" } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("button", { name: "Trends" }));
    const status = await screen.findByRole("status", { name: "" });
    await waitFor(() => expect(status).toHaveTextContent(/^Couldn't load trend\.$/));
    const saying = [...document.querySelectorAll('[role="alert"], [role="status"]')]
      .filter((el) => el.textContent.includes(OUTSIDE));
    expect(saying).toHaveLength(1);                                         // the shell's alert, once
    expect(saying[0]).toHaveAttribute("role", "alert");
    expect(saying[0].closest(".shell")).toBeNull();
  });
});
