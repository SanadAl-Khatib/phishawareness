// Phase 9c, D-b: a local run in Manage -> Campaigns. Its status, tier, vector and GoPhish link are its own (the
// backend refuses each here - sim_guards.refuse_edit), so its row offers no status to choose: it says the status,
// that it is a local run and where it is opened - the Simulations page. Its delete stays, and says what goes with it.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { expectAccessible } from "../test/axe.js";
import { fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";

const M = "/api/v1/tenants/t1/manage";
const RUN = { id: "r1", name: "Payroll check", tier: 3, attack_vector: "link_only", status: "running",
  scheduled_at: null, external_ref: null, created_at: "2026-12-20T09:00:00Z", targets: 4, events: 6, sent: 4,
  local_run: true, notice: null };
const OTHER = { ...RUN, id: "c1", name: "Invoice lure", external_ref: "41", local_run: false };
const HERE = "A local run: open it on the Simulations page.";

afterEach(() => vi.restoreAllMocks());

const row = async (name) => (await screen.findByRole("rowheader", { name })).closest("tr");

test("a local run's row says its status and where it is opened, and offers no status to choose", async () => {
  fakeServer({ [`GET ${M}/campaigns`]: { body: [RUN, OTHER] } });
  const { container } = render(<main><ManageCampaigns tenantId="t1" /></main>);
  const run = within(await row("Payroll check"));
  expect(run.queryByRole("combobox")).not.toBeInTheDocument();
  expect(run.getByText("running")).toBeInTheDocument();
  expect(run.getByText(HERE)).toBeInTheDocument();
  // the other campaign's row as before: its status chosen here, no word of a local run
  const other = within(await row("Invoice lure"));
  expect(other.getByRole("combobox", { name: "Status of Invoice lure" })).toHaveValue("running");
  expect(other.queryByText(HERE)).not.toBeInTheDocument();
  await expectAccessible(container);
});

test("a halted run's row still says its own status", async () => {
  fakeServer({ [`GET ${M}/campaigns`]: { body: [{ ...RUN, status: "halted" }] } });
  render(<ManageCampaigns tenantId="t1" />);
  expect(within(await row("Payroll check")).getByText("halted")).toBeInTheDocument();
});

test("its delete stays, and asks first with what goes with it", async () => {
  const server = fakeServer({ [`GET ${M}/campaigns`]: [{ body: [RUN, OTHER] }, { body: [OTHER] }],
    [`DELETE ${M}/campaigns/r1`]: { body: { deleted: "r1" } } });
  const asked = vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<ManageCampaigns tenantId="t1" />);
  await userEvent.setup().click(within(await row("Payroll check")).getByRole("button", { name: "Delete" }));
  expect(asked.mock.calls).toEqual([
    ['Delete the local run "Payroll check" with its drafts, its emails and its events? Scores refresh on Recompute.']]);
  await waitFor(() => expect(screen.queryByText("Payroll check")).not.toBeInTheDocument());
  expect(server.requests.filter((r) => r.method === "DELETE").map((r) => r.path)).toEqual([`${M}/campaigns/r1`]);
});

test("another campaign's delete asks as before", async () => {
  fakeServer({ [`GET ${M}/campaigns`]: { body: [RUN, OTHER] } });
  const asked = vi.spyOn(window, "confirm").mockReturnValue(false);
  render(<ManageCampaigns tenantId="t1" />);
  await userEvent.setup().click(within(await row("Invoice lure")).getByRole("button", { name: "Delete" }));
  expect(asked.mock.calls).toEqual([['Delete campaign "Invoice lure" and its events? Scores refresh on Recompute.']]);
});

test("a mark that is no true or false is an answer of another shape", async () => {
  fakeServer({ [`GET ${M}/campaigns`]: { body: [{ ...RUN, local_run: "yes" }] } });
  render(<ManageCampaigns tenantId="t1" />);
  expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
  expect(screen.queryByText("Payroll check")).not.toBeInTheDocument();
});
