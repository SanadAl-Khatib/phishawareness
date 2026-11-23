// An allowance's end on "To review" in the words of the dialog and the emails (Phase 7b, review FX34 - W4; N504):
// "until the end of 28 November 2026" - the organisation's last day - not "until Nov 29, 2026, 12:00 AM" (the
// same moment, read as another day). The allowance's `until` is the next midnight in the organisation's time zone
// (N330), which the list is not told: the offsets a time zone can have (UTC-12 to UTC+14) put that moment on a
// midnight only once - but for an organisation near the date line (UTC+12 to +14, or UTC-10 to -12), where two
// days fit: then the moment is said, in the viewer's time, as before. The words are the same wherever the viewer
// is. Only fetch is replaced; the viewer's time zone is set as SignInCountries.test.jsx sets it.
import React from "react";
import process from "node:process";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterAll, afterEach, describe, expect, test, vi } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { localDateTime } from "../time.js";
import { fakeServer, signIn } from "../test/server.js";

// the page is loaded west of UTC (before the imports run), where a day said in the viewer's time would be the
// day before; the run's own zone is put back after this file
const runZone = vi.hoisted(() => {
  const had = globalThis.process.env.TZ;
  globalThis.process.env.TZ = "America/Los_Angeles";
  return had;
});
afterAll(() => {
  if (runZone === undefined) delete process.env.TZ;
  else process.env.TZ = runZone;
});

const US = { code: "US", name: "United States (US)" };
const entry = (until) => ({ id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: "2026-11-18T09:00:00Z", reviewed_by: "boss@example.test",
  note: null, country: { files: US, lookup: null, outside: [US] },
  allowances: [{ id: "a1", scope: "listed", countries: ["US"], until, granted_by: "boss@example.test" }] });

const zone = process.env.TZ;
afterEach(() => {
  process.env.TZ = zone;
  if (zone === undefined) delete process.env.TZ;
});
async function allowedLine(until, viewer) {
  if (viewer) process.env.TZ = viewer;
  signIn({ email: "admin@example.test", role: "org_admin" });
  fakeServer({ "GET /api/v1/review": { body: { entries: [entry(until)] } } });
  render(<ReviewList role="org_admin" />);
  const row = (await screen.findByText("ana@example.test")).closest("li");
  return row.querySelector("ul.allowances li span");
}

describe("the organisation's last day, as the dialog and the emails say it", () => {
  test("Allowed from ... until the end of 28 November 2026 - on the list, at Remove and in its dialog", async () => {
    const said = "Allowed from United States (US) until the end of 28 November 2026 - by boss@example.test.";
    expect(await allowedLine("2026-11-28T23:00:00Z")).toHaveTextContent(said);       // Europe/Paris's midnight
    const remove = screen.getByRole("button", { name: "Remove" });
    expect(remove).toHaveAccessibleDescription(said);
    await userEvent.setup().click(remove);
    expect(within(screen.getByRole("dialog", { name: "Remove this allowance?" })).getByText(said)).toBeInTheDocument();
  });

  test.each([
    ["UTC", "2026-11-29T00:00:00Z"],
    ["Europe/Paris", "2026-11-28T23:00:00Z"],
    ["America/New_York", "2026-11-29T05:00:00Z"],
    ["Asia/Tokyo", "2026-11-28T15:00:00Z"],
    ["Asia/Kolkata (UTC+5:30)", "2026-11-28T18:30:00Z"],
    ["America/St_Johns (UTC-3:30)", "2026-11-29T03:30:00Z"],
  ])("an organisation in %s: the same day for a viewer anywhere", async (_, until) => {
    for (const viewer of ["Asia/Amman", "America/Los_Angeles", "Pacific/Auckland", "UTC"]) {
      expect(await allowedLine(until, viewer)).toHaveTextContent("until the end of 28 November 2026 - by");
      cleanup();
    }
  });
});

describe("near the date line two days fit: the moment is said, in the viewer's time", () => {
  test.each([
    ["UTC+13 or UTC-11 (New Zealand's summer, Samoa)", "2026-11-28T11:00:00Z"],
    ["UTC+12 or UTC-12 (Fiji)", "2026-11-28T12:00:00Z"],
    ["UTC+14 or UTC-10 (Kiribati, Hawaii)", "2026-11-28T10:00:00Z"],
  ])("%s", async (_, until) => {
    const line = await allowedLine(until, "Pacific/Auckland");
    expect(line).toHaveTextContent(`until ${localDateTime(until)} - by boss@example.test.`);
    expect(line).not.toHaveTextContent("the end of");
  });

  test.each(["2026-11-28T23:00:30Z", "2026-11-28T23:00:00.250Z"])("a moment that is no midnight anywhere (%s - not "
    + "on a whole minute) is said as it is", async (until) => {
    const line = await allowedLine(until);
    expect(line).toHaveTextContent(`until ${localDateTime(until)} - by`);
    expect(line).not.toHaveTextContent("the end of");
  });
});
