// Phase 8, N1136: the Overview's tile of the breached figure names what it counts. The server counts the viewer's
// people with a breached password among their campaigns' submissions, each person once (routes_dashboard.py
// `summary`, since 97a1a57 - N1126): the tile said "Breached submissions", "reused a breached password" - a count of
// submissions it is not. It says "People with a breached password", its line "submitted in a campaign".
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2,
                  Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1,
                  employees_with_breached_submission: 3, scope: { department: null } };

async function overview() {
  signIn({ role: "org_admin", tenant_id: "t1" });
  fakeServer({ [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [] },
               [`GET ${D}/campaigns`]: { body: [] }, [`GET ${D}/trend`]: { body: { points: [] } } });
  render(<App />);
  await screen.findByText("Employees scored");
}
const tileOf = (label) => screen.getByText(label, { selector: ".label" }).closest(".stat");

describe("the breached figure's tile (N1136)", () => {
  test("it counts people: its name, its number and its line", async () => {
    await overview();
    const tile = tileOf("People with a breached password");
    expect(tile.querySelector(".value")).toHaveTextContent(/^3$/);
    expect(tile.querySelector(".sub")).toHaveTextContent(/^submitted in a campaign$/);
  });

  test("no tile calls it a count of submissions", async () => {
    await overview();
    const tiles = screen.getByText("Employees scored").closest(".tiles");
    expect(within(tiles).queryByText(/submissions/i)).toBeNull();
    expect(within(tiles).queryByText(/reused a breached password/)).toBeNull();
  });
});
