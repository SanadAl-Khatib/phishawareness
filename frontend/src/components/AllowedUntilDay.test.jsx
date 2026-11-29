// "Allow until" goes by the organisation's own days (Phase 7b, review FX66 - N507; before it, FX34's W4 - N504).
// Each entry of GET /api/v1/review carries `time_zone`: its organisation's saved time zone (null: none, or no
// organisation - then the days are UTC's, as the server counts them). The dialog's date field offers that
// organisation's days - today, the default a week on, at most 30 days on - and an active allowance names its last
// day by that zone exactly: "until the end of 28 November 2026", as the dialog and the emails say - wherever the
// viewer is, and near the date line too (FX34 had to infer the day from the moment alone, and said the moment
// there). A zone this browser does not know counts as UTC (the portal page's rule, N595). The list's shape check
// takes the field: one that is not a string is no proper answer. Only fetch is replaced; the clock (Date only) and
// the viewer's time zone are set.
import React from "react";
import process from "node:process";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterAll, afterEach, describe, expect, test, vi } from "vitest";
import ReviewList from "./ReviewList.jsx";
import { fakeServer, signIn } from "../test/server.js";

// the page is loaded west of UTC, the run's own zone put back after this file
const runZone = vi.hoisted(() => {
  const had = globalThis.process.env.TZ;
  globalThis.process.env.TZ = "America/Los_Angeles";
  return had;
});
afterAll(() => {
  if (runZone === undefined) delete process.env.TZ;
  else process.env.TZ = runZone;
});
const zone = process.env.TZ;
afterEach(() => {
  vi.useRealTimers();
  process.env.TZ = zone;
});

const US = { code: "US", name: "United States (US)" };
const entry = (extra = {}) => ({ id: "e1", account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind: "blocked_country", high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24",
  at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null, note: null,
  country: { files: US, lookup: null, outside: [US] }, allowances: [], time_zone: null, ...extra });
const allowance = (until) => ({ id: "a1", scope: "listed", countries: ["US"], until, granted_by: "boss@example.test" });

async function list(entries, routes = {}) {
  signIn({ email: "admin@example.test", role: "org_admin" });
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ "GET /api/v1/review": { body: { entries } }, ...routes });
  render(<ReviewList role="org_admin" />);
  await screen.findByRole("heading", { name: "What the sign-in watch noticed" });   // RA9
  return server;
}
const allowedLine = async (account = "ana@example.test") => (await screen.findByText(account))
  .closest("li").querySelector("ul.allowances li span");

describe("an allowance's last day, by its organisation's time zone", () => {
  test.each([
    ["Europe/Paris", "2026-11-28T23:00:00Z", "28 November 2026"],
    ["America/New_York", "2026-11-29T05:00:00Z", "28 November 2026"],
    ["Asia/Kolkata", "2026-11-28T18:30:00Z", "28 November 2026"],
    // near the date line - the day FX34's inference could not tell
    ["Pacific/Auckland", "2026-11-28T11:00:00Z", "28 November 2026"],
    ["Pacific/Pago_Pago", "2026-11-28T11:00:00Z", "27 November 2026"],
    ["Pacific/Kiritimati", "2026-11-28T10:00:00Z", "28 November 2026"],
    ["Pacific/Honolulu", "2026-11-28T10:00:00Z", "27 November 2026"],
    // no zone, or one this browser does not know: UTC's days
    [null, "2026-11-29T00:00:00Z", "28 November 2026"],
    ["Mars/Olympus_Mons", "2026-11-29T00:00:00Z", "28 November 2026"],
  ])("%s: until %s is the end of %s - for a viewer anywhere", async (tz, until, day) => {
    for (const viewer of ["America/Los_Angeles", "Asia/Amman", "Pacific/Auckland"]) {
      process.env.TZ = viewer;
      await list([entry({ time_zone: tz, allowances: [allowance(until)] })]);
      expect(await allowedLine()).toHaveTextContent(
        `Allowed from United States (US) until the end of ${day} - by boss@example.test.`);
      cleanup();
    }
  });

  test("each entry by its own organisation's zone - the super administrator's list spans organisations", async () => {
    signIn({ email: "root@example.test", role: "super_admin" });
    fakeServer({ "GET /api/v1/review": { body: { entries: [
      entry({ time_zone: "Pacific/Auckland", allowances: [allowance("2026-11-28T11:00:00Z")] }),
      entry({ id: "e2", account: "ben@example.test", organisation: "Fabrikam", time_zone: "Pacific/Pago_Pago",
              allowances: [{ ...allowance("2026-11-28T11:00:00Z"), id: "a2" }] })] } } });
    render(<ReviewList role="super_admin" />);
    expect(await allowedLine()).toHaveTextContent("until the end of 28 November 2026");
    expect(await allowedLine("ben@example.test")).toHaveTextContent("until the end of 27 November 2026");
  });

  test("Remove's description and its question say the same day - the organisation's, not UTC's", async () => {
    await list([entry({ time_zone: "Pacific/Pago_Pago", allowances: [allowance("2026-11-28T11:00:00Z")] })]);
    const said = "Allowed from United States (US) until the end of 27 November 2026 - by boss@example.test.";
    const remove = within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Remove" });
    expect(remove).toHaveAccessibleDescription(said);
    await userEvent.setup().click(remove);
    expect(within(screen.getByRole("dialog", { name: "Remove this allowance?" })).getByText(said)).toBeInTheDocument();
  });
});

describe("the dialog's days are the organisation's", () => {
  // each at a moment where the organisation's date is not the viewer's
  async function dialogDays(tz, now, viewer) {
    process.env.TZ = viewer;
    vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
    vi.setSystemTime(new Date(now));
    const server = await list([entry({ time_zone: tz })],
                              { "POST /api/v1/review/e1/allow": { body: { status: "allowed", allowance: allowance(
                                "2026-12-01T11:00:00Z") } } });
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("ana@example.test")).closest("li"))
      .getByRole("button", { name: "Allow until" }));
    const date = within(screen.getByRole("dialog")).getByLabelText("Until the end of");
    const days = [date.min, date.value, date.max];
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Allow" }));
    await vi.waitFor(() => expect(server.sent("POST /api/v1/review/e1/allow")).toHaveLength(1));
    return { days, sent: server.sent("POST /api/v1/review/e1/allow")[0].json().until };
  }

  test.each([
    // 24 Nov 01:00 in Auckland; 23 Nov 04:00 for a viewer in Los Angeles
    ["Pacific/Auckland", "2026-11-23T12:00:00Z", "America/Los_Angeles", ["2026-11-24", "2026-12-01", "2026-12-24"]],
    // 22 Nov 23:30 in Pago Pago; 23 Nov 13:30 for a viewer in Amman
    ["Pacific/Pago_Pago", "2026-11-23T10:30:00Z", "Asia/Amman", ["2026-11-22", "2026-11-29", "2026-12-22"]],
    // 23 Nov 23:30 in UTC; 24 Nov 02:30 for a viewer in Amman
    [null, "2026-11-23T23:30:00Z", "Asia/Amman", ["2026-11-23", "2026-11-30", "2026-12-23"]],
    ["Mars/Olympus_Mons", "2026-11-23T23:30:00Z", "Asia/Amman", ["2026-11-23", "2026-11-30", "2026-12-23"]],
  ])("%s: today, a week on by default, at most 30 days on - not the viewer's days", async (tz, now, viewer, days) => {
    const { days: shown, sent } = await dialogDays(tz, now, viewer);
    expect(shown).toEqual(days);
    expect(sent).toBe(days[1]);
  });
});

test("the list's shape check takes the zone: one that is not a string is no proper answer", async () => {
  await list([entry({ time_zone: 5 })]);
  expect(await screen.findByText(/Could not load the list: The server did not answer properly/)).toBeInTheDocument();
});
