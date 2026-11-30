// Phase 8's fix round, R-3 with the manager's N1134: Campaign alerts counts only the submissions of the campaigns its
// list shows - the six newest - and opening marks only those as seen. A new submission in an older campaign (the
// seventh or later) was counted in the badge and the button's name, the open list showed nothing new, and opening
// marked the hidden one as seen: the person never saw what the count had said. A campaign not shown keeps what was
// seen of it, so it is counted once it is among the six shown; one no longer listed is forgotten, as before; a stored
// value of another shape counts as none (the storage rule).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const KEY = "phish_campaign_alerts_t1";
const CAMP = (n, submitted) => ({ campaign_id: `c${n}`, name: `Campaign ${n}`, vector: "credential_harvest", tier: 2,
  targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0 });
const EIGHT = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => CAMP(n, n + 1));             // newest first, as the server sends them
const SEEN = Object.fromEntries(EIGHT.map((c) => [c.campaign_id, c.submitted]));
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
const stored = () => JSON.parse(localStorage.getItem(KEY));

async function console_(seen) {
  window.history.replaceState(null, "", "/#/overview");
  localStorage.setItem(KEY, JSON.stringify(seen));
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/campaigns`]: { body: EIGHT },
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("Campaign alerts counts and marks only what it shows (R-3, N1134)", () => {
  test("a new submission in the eighth-newest campaign is not counted: the list does not show it", async () => {
    const user = await console_({ ...SEEN, c2: 2, c8: 8 });               // 1 new in c2 (shown), 1 in c8 (not)
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new");
    expect(screen.getByText("1", { selector: ".alerts-badge" })).toBeInTheDocument();
    await user.click(bell());
    expect(within(region()).getAllByRole("listitem")).toHaveLength(6);
    expect(within(region()).queryByText(/Campaign 8/)).toBeNull();
  });

  test("opened: the six shown are seen; one not shown keeps what was seen of it", async () => {
    const user = await console_({ ...SEEN, c2: 1, c8: 8 });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));   // c2: 3 submitted, 1 seen
    await user.click(bell());
    await waitFor(() => expect(stored().c2).toBe(3));
    expect(stored()).toEqual({ ...SEEN, c8: 8 });
    expect(bell()).toHaveAccessibleName("Campaign alerts");
  });

  test("one no longer listed is forgotten; a stored value of another shape counts as none", async () => {
    const user = await console_({ ...SEEN, c8: "x", gone: 4 });
    await user.click(bell());
    await waitFor(() => expect(region()).not.toBeNull());
    await waitFor(() => expect(stored()).not.toHaveProperty("gone"));
    const { c8, ...rest } = SEEN;
    expect(c8).toBe(9);
    expect(stored()).toEqual(rest);
  });
});
