// Phase 9c, D3 (decision 27 (1)): who was sent a campaign is a figure of its own - Manage -> Campaigns shows it in a
// column beside the targets and the events, which leave it out (backend manage/campaigns.py); the Integration tab's
// Connection status shows GoPhish's sends among its event kinds, and says what its other events are: a local run's
// own, the events API's (a service token's - made on this same tab), an import's or sample data's - "sample-data
// events ... are also scored" was not true of them. A campaign with no send on record shows "-", never a 0.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import StatusPanel from "./integration/StatusPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const CAMPAIGN = { id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest", status: "running",
  scheduled_at: null, external_ref: "41", created_at: "2026-11-01T09:00:00Z", targets: 12, events: 5, sent: 9,
  notice: null };
const source = (name, total, kinds = {}) => ({ source: name, total_events: total, events_24h: 0, last_event_at: null,
  event_types: kinds });
const STATUS = { tenant_id: "t1", webhook_secret_set: true, ingest_token_set: true, linked_campaigns: 1,
  total_campaigns: 2, sources: [source("gophish", 7, { sent: 4, clicked: 3 }), source("beacon", 0)], other_events: 0,
  last_event_at: null };

describe("Manage -> Campaigns", () => {
  test("shows how many people were sent each campaign, in a column of its own", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [CAMPAIGN] } });
    render(<ManageCampaigns tenantId="t1" />);
    const row = (await screen.findByRole("rowheader", { name: "Invoice lure" })).closest("tr");
    const heads = screen.getAllByRole("columnheader").map((h) => h.textContent);
    expect(heads).toEqual(["Name", "Tier", "Vector", "Status", "Targets", "Sent", "Events", "GoPhish", "Actions"]);
    const cells = within(row).getAllByRole("cell").map((c) => c.textContent);
    expect([cells[3], cells[4], cells[5], cells[6]]).toEqual(["12", "9", "5", "41"]);
  });

  test("the empty list's line spans every column", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [] } });
    render(<ManageCampaigns tenantId="t1" />);
    const line = await screen.findByText(/No campaigns yet/);
    expect(line.closest("td").colSpan).toBe(screen.getAllByRole("columnheader").length);
  });

  test("a campaign with no send on record says so, never a 0", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [{ ...CAMPAIGN, sent: null },
      { ...CAMPAIGN, id: "c2", name: "Not sent yet", sent: 0 }] } });
    render(<ManageCampaigns tenantId="t1" />);
    const sent = async (name) => within((await screen.findByRole("rowheader", { name })).closest("tr"))
      .getAllByRole("cell")[4].textContent;
    expect(await sent("Invoice lure")).toBe("-");
    expect(await sent("Not sent yet")).toBe("0");
  });

  test("a sent figure that is no number is an answer of another shape", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [{ ...CAMPAIGN, sent: "9" }] } });
    render(<ManageCampaigns tenantId="t1" />);
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByText("Invoice lure")).not.toBeInTheDocument();
  });
});

test("the webhook's own sentence names every kind of event it keeps, the sends among them", () => {
  const words = readFileSync(join(process.cwd(), "src", "components", "Integration.jsx"), "utf-8").replace(/\s+/g, " ");
  expect(words).toContain("real campaign events (sent / opened / clicked / submitted / reported)");
});

describe("Connection status", () => {
  const drawn = async (status) => {
    fakeServer({ [`GET ${M}/integration/status`]: { body: status } });
    const { container } = render(<StatusPanel tenantId="t1" />);
    await screen.findByText(/campaigns linked to a GoPhish id/);
    return container.querySelector(".status-foot").textContent;
  };

  test("GoPhish's sends are shown among its kinds of event", async () => {
    await drawn(STATUS);
    expect(screen.getByText("sent 4")).toBeInTheDocument();
    expect(screen.getByText("clicked 3")).toBeInTheDocument();
  });

  test.each([
    [0, "1 of 2 campaigns linked to a GoPhish id."],
    [1, "1 of 2 campaigns linked to a GoPhish id. 1 other event came neither from GoPhish nor from the landing beacon "
        + "(a local run, the events API or a CSV import, or sample data)."],
    [6, "1 of 2 campaigns linked to a GoPhish id. 6 other events came neither from GoPhish nor from the landing beacon "
        + "(a local run, the events API or a CSV import, or sample data)."],
  ])("%i other events are said as what they are", async (other_events, said) => {
    expect(await drawn({ ...STATUS, other_events })).toBe(said);
  });
});
