// A lock on the code to go on that ends after midnight says the date too (Phase 7b, review FX63). The dialog says
// from when codes are checked again: the time when that is today, the date and time when it is not (twoStep.js
// checkedAgain). ConfirmNetwork.test.jsx's lock test took "now + 15 minutes" and expected the time alone - so it
// failed whenever it ran in the quarter of an hour before midnight (the runs of 23 Nov at 23:50 and 23:57: "Try
// again after Nov 24, 2026, 12:05 AM." for "Try again after 12:05 AM."). Its clock is set to midday now; this
// one sets it to 23:50. Only fetch is replaced - and, here, the date the page reads.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, onTestFinished, test, vi } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";
import { localDate, localDateTime } from "../time.js";

const PAUSED_SAID = "This sign-in is being used from a network it has not used before. Type the code from your "
  + "authenticator app to go on.";
const LOCKED_SAID = "Too many wrong codes for this account - codes are not checked again for a while.";
const SCORES = { scored: 7, campaigns: 2, mean_hrs: 41, max_hrs: 80, mean_susceptibility: 0.3,
                 employees_with_breached_submission: 1, band_distribution: {}, scope: null };

test("at 23:50, a 15-minute lock ends tomorrow: the dialog says its date and time", async () => {
  vi.useFakeTimers({ toFake: ["Date"], shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 10, 23, 23, 50, 0));
  onTestFinished(() => vi.useRealTimers());
  const until = new Date(Date.now() + 15 * 60_000).toISOString();
  signIn({ email: "ana@example.test" });
  fakeServer({
    "GET /api/v1/tenants/t1/dashboard/summary": [{ status: 401, body: { detail: PAUSED_SAID, code: "confirm_again" } },
                                                 { body: SCORES }],
    "GET /api/v1/tenants/t1/dashboard/departments": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/dashboard/trend": { body: [] },
    "POST /api/v1/auth/session/confirm": { status: 429, headers: { "Retry-After": "900" },
                                           body: { detail: LOCKED_SAID, code: "locked", until } },
  });
  render(<App />);
  const user = userEvent.setup();
  const box = await screen.findByRole("dialog", { name: "Type your code to go on" });
  await user.type(within(box).getByLabelText("Code from your authenticator app"), "123456");
  await user.click(within(box).getByRole("button", { name: "Go on" }));
  await waitFor(() => expect(within(box).getByRole("alert"))
    .toHaveTextContent(`${LOCKED_SAID} Try again after ${localDateTime(until)}.`));
  // tomorrow's date, said - in the viewer's own form of a date (time.js: the default locale; review FX96, RF2-8 (b):
  // "Nov 24, 2026" held only where dates are written so)
  expect(localDateTime(until)).toContain(localDate(new Date(2026, 10, 24, 12, 0, 0).toISOString()));
});
