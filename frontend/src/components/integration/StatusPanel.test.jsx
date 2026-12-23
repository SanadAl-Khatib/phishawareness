// Phase 9c, I-a (the last check's critic-1; the manager's call N3669): what each card of the connection status counts.
// It counts the rows stored and dates the newest. A visit that only makes a known stay longer changes a row and adds none
// (recipients.record_landing_events), and a signal told again is not stored: with "last: 3 d ago" beside a beacon that had
// just been heard, the card said that it was not. It says what it knows: the last NEW event, and on the beacon's card that
// a repeat visit may add none.
import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { fakeServer } from "../../test/server.js";
import StatusPanel from "./StatusPanel.jsx";

const daysAgo = (n) => new Date(Date.now() - n * 864e5 - 6e4).toISOString();
const GOPHISH = { source: "gophish", total_events: 12, events_24h: 3, last_event_at: daysAgo(0), event_types: { clicked: 12 } };
const BEACON = { source: "beacon", total_events: 4, events_24h: 0, last_event_at: daysAgo(3),
  event_types: { clicked: 1, dwell: 1, field_focus: 1, typed_no_submit: 1 } };
const SILENT = { source: "beacon", total_events: 0, events_24h: 0, last_event_at: null, event_types: {} };
const REPEAT = "A repeat visit may add no event: each signal is kept once for a person and campaign, and a longer "
  + "stay usually replaces the shorter one.";

async function cards(...sources) {
  fakeServer({ "GET /api/v1/tenants/t1/manage/integration/status": { body: { tenant_id: "t1", webhook_secret_set: true,
    ingest_token_set: true, linked_campaigns: 1, total_campaigns: 2, sources, other_events: 0, last_event_at: null } } });
  render(<main><StatusPanel tenantId="t1" /></main>);
  const beacon = (await screen.findByText("Landing beacon")).closest(".status-card");
  return [screen.getByText("GoPhish webhook").closest(".status-card"), beacon].map((card) =>
    [...card.querySelectorAll(".status-sub")].map((line) => line.textContent));
}

test("each card dates its last new event, and the beacon's says that a repeat visit may add none", async () => {
  expect(await cards(GOPHISH, BEACON)).toEqual([
    ["events total - 3 in last 24h", "last new: 1 min ago"],
    ["events total - 0 in last 24h", "last new: 3 d ago", REPEAT],
  ]);
});

test("a beacon never heard says so, and nothing of repeats", async () => {
  expect(await cards(GOPHISH, SILENT)).toEqual([
    ["events total - 3 in last 24h", "last new: 1 min ago"],
    ["events total - 0 in last 24h", "last new: never"],
  ]);
});
