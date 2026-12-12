// Phase 8, N1404's console side - the manager's reading of a4905a9: a failed mark's line ("Couldn't mark these as
// seen ...") stands only for the opening and the read whose mark failed. An opening with nothing to mark says nothing
// (another tab of the account marked, and this tab's next read is up to date); a mark sent for an older read that
// fails late says nothing under the newer one (a Recompute ending while the alerts are open); a reopening's own mark
// on its way is not described by the last opening's failure. (Another organisation draws a new bell: App keys it.)
// Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const MARK = `POST ${D}/campaigns/seen`;
const RECOMPUTE = "POST /api/v1/tenants/t1/recompute";
const BUSY = { status: 503, body: { detail: "The server is busy." } };
const CAMP = (id, submitted, seen) => ({ campaign_id: id, name: `Campaign ${id}`, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen, department: null });
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
const line = () => within(region()).getByRole("status").textContent;
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 150); }); });

async function console_(mark, recompute = { body: { scored: 3 } }) {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/campaigns`]: { body: [CAMP("c1", 3, 2)] }, [MARK]: mark,
    [RECOMPUTE]: recompute });
  render(<App />);
  await screen.findByRole("banner");
  await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
  return { server, user: userEvent.setup() };
}

describe("a failed mark is said for its own opening and read only", () => {
  test("an opening with nothing to mark says nothing - the last one's failure is over", async () => {
    const { server, user } = await console_(BUSY);
    await user.click(bell());
    await waitFor(() => expect(line()).toMatch(/^Couldn't mark these as seen/));
    await user.keyboard("{Escape}");
    server.on(`GET ${D}/campaigns`, { body: [CAMP("c1", 3, 3)] });            // another tab of the account marked
    await user.click(screen.getByRole("button", { name: /Recompute/ }));       // a new round: read again
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    await user.click(bell());
    await settle();
    expect(server.sent(MARK)).toHaveLength(1);                                 // nothing to mark
    expect(line()).not.toMatch(/Couldn't mark/);
  });

  test("a mark sent for an older read that fails late says nothing under the newer one", async () => {
    const mark = deferred();
    const recompute = deferred();
    const { server, user } = await console_(() => mark.promise, () => recompute.promise);
    server.on(`GET ${D}/campaigns`, { body: [CAMP("c1", 3, 3)] });            // the next read: up to date
    await user.click(screen.getByRole("button", { name: /Recompute/ }));       // on its way
    await user.click(bell());                                                  // open: the mark, for the first read
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    await act(async () => { recompute.resolve({ body: { scored: 3 } }); });    // ends while the alerts are open
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    expect(region()).not.toBeNull();
    await act(async () => { mark.resolve(BUSY); });
    await settle();
    expect(line()).not.toMatch(/Couldn't mark/);
  });

  test("a reopening's own mark on its way is not described by the last opening's failure", async () => {
    const second = deferred();
    const { server, user } = await console_([BUSY, () => second.promise]);
    await user.click(bell());
    await waitFor(() => expect(line()).toMatch(/^Couldn't mark these as seen/));
    await user.keyboard("{Escape}");
    await user.click(bell());                                                  // the same read, a new opening
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(2));
    await settle();
    expect(line()).not.toMatch(/Couldn't mark/);
    await act(async () => { second.resolve({ body: { status: "seen" } }); });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
  });
});
