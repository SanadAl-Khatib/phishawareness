// Phase 8's fix round, R-3 with the manager's N1134: Campaign alerts counts only the submissions of the campaigns its
// list shows - the six newest - and opening marks only those as seen. A new submission in an older campaign (the
// seventh or later) was counted in the badge and the button's name, the open list showed nothing new, and opening
// marked the hidden one as seen: the person never saw what the count had said. A campaign not shown keeps what was
// seen of it, so it is counted once it is among the six shown. Changed on purpose (N1404): what was seen is the
// account's, kept on the server - the read's `seen`, and the mark an opening sends - no longer the browser's; one not
// shown whose figure fell below what was seen is brought down to it (the manager's N1505).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const MARK = `POST ${D}/campaigns/seen`;
const CAMP = (n, submitted, seen = 0) => ({ campaign_id: `c${n}`, name: `Campaign ${n}`, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen, department: null });
const EIGHT = [1, 2, 3, 4, 5, 6, 7, 8].map((n) => CAMP(n, n + 1));             // newest first, as the server sends them
const SEEN = Object.fromEntries(EIGHT.map((c) => [c.campaign_id, c.submitted]));
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
// each campaign as the read gives it, with what this account was shown of it (the server's `seen`)
async function console_(seen) {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])),
    [`GET ${D}/campaigns`]: { body: EIGHT.map((c) => ({ ...c, seen: seen[c.campaign_id] ?? 0 })) },
    [MARK]: { body: { status: "seen" } }, "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("Campaign alerts counts and marks only what it shows (R-3, N1134)", () => {
  test("a new submission in the eighth-newest campaign is not counted: the list does not show it", async () => {
    const { user } = await console_({ ...SEEN, c2: 2, c8: 8 });           // 1 new in c2 (shown), 1 in c8 (not)
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new");
    expect(screen.getByText("1", { selector: ".alerts-badge" })).toBeInTheDocument();
    await user.click(bell());
    expect(within(region()).getAllByRole("listitem")).toHaveLength(6);
    expect(within(region()).queryByText(/Campaign 8/)).toBeNull();
  });

  test("opened: the six shown are seen; one not shown keeps what was seen of it", async () => {
    const { server, user } = await console_({ ...SEEN, c2: 1, c8: 8 });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));   // c2: 3 submitted, 1 seen
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(server.sent(MARK)[0].json()).toEqual({ campaigns: [{ campaign_id: "c2", submitted: 3 }], department: null });   // not c8
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
  });

  // changed on purpose (N1404, N1505): the browser keeps nothing to forget - a campaign not shown whose figure fell
  // below what was seen is brought down to it, so a later rise is new again
  test("one not shown whose figure fell below what was seen is brought down to it - nothing else is named",
    async () => {
    const { server, user } = await console_({ ...SEEN, c8: 12 });          // c8: 9 now, 12 seen
    await user.click(bell());
    await waitFor(() => expect(region()).not.toBeNull());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(server.sent(MARK)[0].json()).toEqual({ campaigns: [{ campaign_id: "c8", submitted: 9 }], department: null });
  });
});
