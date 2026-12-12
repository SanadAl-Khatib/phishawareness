// Phase 8, N1138 (the user, 30 Nov): every time the console writes is a 24-hour time, as the portal's - the top
// bar's "Signed in until" (time.js), and the account link page's "works until", which wrote its own (the browser's
// default form, "10/1/2026, 7:30:00 PM") and is now written as every other date and time of the console. In the
// viewer's own language: the language's words for the halves of the day never appear (time24.test.js says why).
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { localDateTime } from "../time.js";
import { fakeServer, signIn } from "../test/server.js";

const DAY_HALVES = (() => {
  const twelve = new Intl.DateTimeFormat(undefined, { hour: "numeric", hourCycle: "h12", timeZone: "UTC" });
  return [Date.UTC(2026, 10, 30, 3), Date.UTC(2026, 10, 30, 15)]
    .map((ms) => twelve.formatToParts(ms).find((p) => p.type === "dayPeriod")?.value).filter(Boolean);
})();
const noDayHalf = (text) => { for (const half of DAY_HALVES) expect(text).not.toContain(half); };
const clock = (iso) => new Intl.DateTimeFormat(undefined, { timeStyle: "short", hourCycle: "h23" })
  .format(new Date(iso));

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = {
  ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
  "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "GET /api/v1/review": NOT_HERE,
  "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
};
const TOKEN = "Abc_def-0123456789abcdefghijklmnopqrstuvwxy";
const INSPECT = "POST /api/v1/account/link/inspect";
const INVITE = { purpose: "invite", email: "new.person@example.test", organisation: "Northwind Traders",
                 expires_at: "2026-10-01T16:30:00Z" };

describe("every time the console writes is a 24-hour time (N1138)", () => {
  test("the language has words for the two halves of the day - the checks below look for them", () => {
    expect(DAY_HALVES).toHaveLength(2);
  });

  test("the top bar: Signed in until", async () => {
    const until = new Date(Date.now() + 8 * 3600_000).toISOString();
    signIn({ signed_in_until: until });
    fakeServer({ ...READS, "GET /api/v1/auth/session": () => ({ body: {
      role: "org_admin", tenant_id: "t1", email: "admin@example.test", department_scope: null,
      signed_in_until: until, idle_until: new Date(Date.now() + 30 * 60_000).toISOString(),
      now: new Date().toISOString() } }) });
    render(<App />);
    const line = await within(await screen.findByRole("main")).findByText(/^Signed in until/);
    expect(line.textContent).toBe(`Signed in until ${clock(until)}`);
    noDayHalf(line.textContent);
  });

  test("the account link page: works until - written as the console's other dates and times", async () => {
    fakeServer({ [INSPECT]: { body: INVITE } });
    render(<App initialLink={TOKEN} />);
    const note = await screen.findByText(/^This link works until/);
    expect(note.textContent).toBe(`This link works until ${localDateTime(INVITE.expires_at)}.`);
    expect(note.textContent).toContain(clock(INVITE.expires_at));
    noDayHalf(note.textContent);
  });

  test("the account link page: an end it cannot read is not written", async () => {
    fakeServer({ [INSPECT]: { body: { ...INVITE, expires_at: "soon" } } });
    render(<App initialLink={TOKEN} />);
    expect(await screen.findByRole("heading", { name: "Accept your invitation" })).toBeInTheDocument();
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
    expect(screen.queryByText(/works until/)).toBeNull();
  });
});
