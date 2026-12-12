// Phase 8, F9 - "Campaign alerts", by the user's answers of 29 November (GATE1_PHASE8.md section 10, point 2): it lists
// the campaigns where someone submitted credentials, up to six, each as "name: n submitted, m reported"; its badge
// counts only the submissions new to this account - a report is shown in the line and never counted; what the account
// was shown is kept ON THE SERVER, per account (N1404 = D, the user's answer of 30 Nov: the read's `seen`, and a mark
// when the alerts are opened - AlertsSeenServer.test.jsx has the rest); the browser keeps nothing of it; it reads
// at start and after a Recompute FROM THE CAMPAIGNS READ THE OVERVIEW MAKES (no extra request when the Overview read;
// no new endpoint); a department viewer's entry opens the Overview's campaigns panel; a failed read says so. And the
// plan's: a disclosure button (aria-expanded, aria-controls; the count in its name) over a labelled region with a
// heading; Escape or a click outside closes it - Escape gives the focus back to the button; "Checking campaigns..." while
// read; closed by "Still there?" and every dialog; none without an organisation open; fits 320 px.
import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { media, rulesFor } from "../test/css.js";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";
import { setSession, sharedCampaigns } from "../api.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const CAMP = (id, name, submitted, reported, seen = 0) => ({ campaign_id: id, name, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported, seen, department: null });
const LIST = [CAMP("c1", "Invoice lure", 2, 5), CAMP("c2", "Parcel notice", 0, 3), CAMP("c3", "Payroll update", 4, 0)];
const MARK = `POST ${D}/campaigns/seen`;                  // Campaign alerts' mark (N1404)
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2, Critical: 1 },
  mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1, employees_with_breached_submission: 1,
  scope: { department: "Finance" }, scores_as_of: new Date().toISOString() };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
const lines = () => within(region()).getAllByRole("listitem").map((li) => li.textContent);

async function console_(hash = "#/overview", campaigns = { body: LIST }, profile = ANA, routes = {}) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(profile);
  const server = fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/campaigns`]: campaigns, [MARK]: { body: { status: "seen" } },
    ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("Campaign alerts (F9)", () => {
  test("a disclosure button in the top bar; its count - new submissions only - in its name", async () => {
    await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));    // 2 + 4: reports never
    expect(bell()).toHaveAttribute("aria-expanded", "false");
    expect(bell().closest("header, .topbar")).not.toBeNull();
  });

  test("open: a region named by its heading - the campaigns with submissions, each in the user's words", async () => {
    const { user } = await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    await user.click(bell());
    expect(bell()).toHaveAttribute("aria-expanded", "true");
    expect(bell()).toHaveAttribute("aria-controls", region().id);
    expect(within(region()).getByRole("heading", { name: "Campaign alerts" })).toBeInTheDocument();
    // changed on purpose (F9b): in the read's own order - the server sends the newest first
    expect(lines()).toEqual(["Invoice lure: 2 submitted, 5 reported", "Payroll update: 4 submitted, 0 reported"]);
  });

  // F9b (the manager's lead): the campaigns read comes newest first (backend routes_dashboard.py `campaigns` sorts by
  // `created_at`, newest first - the Overview's panel says "most recent first"): the alerts keep that order - the
  // user's "newest first" - whatever the counts, the first six with a submission
  test("newest first: the read's own order, whatever the counts - the first six with a submission", async () => {
    const sent = [CAMP("n1", "Newest", 1, 0), CAMP("n2", "Quiet", 0, 4), CAMP("n3", "Older", 9, 0),
      ...Array.from({ length: 6 }, (_, i) => CAMP(`o${i}`, `Oldest ${i}`, 20 + i, 0))];
    const { user } = await console_("#/overview", { body: sent });
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    await user.click(bell());
    expect(lines().map((line) => line.split(":")[0]))
      .toEqual(["Newest", "Older", "Oldest 0", "Oldest 1", "Oldest 2", "Oldest 3"]);
  });

  // changed on purpose (N1404): marked on the server, for this account - no longer kept by the browser
  test("opened, what it showed is marked seen on the server: the count goes; the browser keeps nothing", async () => {
    const { server, user } = await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    await user.click(bell());
    await waitFor(() => expect(server.sent(MARK)).toHaveLength(1));
    expect(server.sent(MARK)[0].json()).toEqual({ campaigns: [{ campaign_id: "c1", submitted: 2 },
                                                            { campaign_id: "c3", submitted: 4 }], department: null });
    expect(Object.keys(localStorage).filter((k) => k.startsWith("phish_campaign_alerts_"))).toEqual([]);
    await user.keyboard("{Escape}");
    expect(bell()).toHaveAccessibleName("Campaign alerts");
  });

  // changed on purpose (N1404): what was seen is the read's `seen` - the account's, kept on the server
  test("only what is new is counted: a campaign seen at 2 with 3 now is 1 new", async () => {
    await console_("#/overview", { body: [CAMP("c1", "Invoice lure", 3, 9, 2),
                                          CAMP("c3", "Payroll update", 4, 2, 4)] });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 1 new"));
  });

  test("it reads from the Overview's read - no request of its own when the Overview read", async () => {
    const { server, user } = await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(1);
    await user.click(within(sections()).getByRole("link", { name: "Trends" }));
    await user.click(within(sections()).getByRole("link", { name: "Overview" }));
    await waitFor(() => expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(2));   // the Overview reads afresh
  });

  test("a read is never another account's, and a failed one is not kept", async () => {
    signIn(ANA);
    const server = fakeServer({ [`GET ${D}/campaigns`]: [{ status: 500, body: { detail: "busy" } }, { body: LIST }] });
    await expect(sharedCampaigns("t1", 0)).rejects.toThrow();
    await sharedCampaigns("t1", 0);                                       // failed: read again
    await sharedCampaigns("t1", 0);                                       // kept: no request
    expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(2);
    setSession({ ...ANA, email: "bo@example.test" });
    await sharedCampaigns("t1", 0);
    expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(3);
  });

  test("... and reads at start where the Overview is not shown - once", async () => {
    const { server } = await console_("#/trends", { body: LIST });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(1);
  });

  // changed on purpose (N1404): the second read carries what the opening's mark stored - the server's `seen`
  test("after a Recompute it reads again", async () => {
    const { server, user } = await console_("#/overview", [{ body: LIST },
      { body: [CAMP("c1", "Invoice lure", 2, 5, 2), LIST[1], CAMP("c3", "Payroll update", 7, 0, 4)] }],
      ANA, { "POST /api/v1/tenants/t1/recompute": { body: { scored: 3 } } });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    await user.click(bell());
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: /Recompute/ }));
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 3 new"));
    expect(server.sent(`GET ${D}/campaigns`)).toHaveLength(2);
  });

  test("while read it says so; a failed read says it failed; none to show says so", async () => {
    const late = deferred();
    const { user } = await console_("#/trends", () => late.promise);
    await user.click(bell());
    await waitFor(() => expect(within(region()).getByRole("status")).toHaveTextContent("Checking campaigns..."));
    late.resolve({ status: 503, body: { detail: "The scores are being recomputed." } });
    expect(await within(region()).findByText("Couldn't load campaigns: The scores are being recomputed."))
      .toBeInTheDocument();
  });

  test("none with a submission: it says there is nothing to review", async () => {
    const { user } = await console_("#/overview", { body: [CAMP("c2", "Parcel notice", 0, 3)] });
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts"));
    await user.click(bell());
    expect(await within(region()).findByText("No submissions to review.")).toBeInTheDocument();
  });

  test("up to six", async () => {
    const many = Array.from({ length: 8 }, (_, i) => CAMP(`m${i}`, `Lure ${i}`, i + 1, 0));
    const { user } = await console_("#/overview", { body: many });
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    await user.click(bell());
    expect(lines()).toHaveLength(6);
  });

  test("Escape closes it and gives the focus back; a click outside closes it", async () => {
    const { user } = await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    await user.click(bell());
    await user.tab();
    expect(region().contains(document.activeElement)).toBe(true);
    await user.keyboard("{Escape}");
    expect(region()).toBeNull();
    expect(bell()).toHaveFocus();
    await user.click(bell());
    fireEvent.mouseDown(document.querySelector("main h1"));
    expect(region()).toBeNull();
  });

  test("an entry opens Manage's Campaigns - a department viewer's, the Overview's campaigns panel", async () => {
    const { user } = await console_("#/trends", { body: LIST }, ANA,
      { "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    await user.click(bell());
    await user.click(within(region()).getByRole("button", { name: /Payroll update/ }));
    expect(region()).toBeNull();
    expect(window.location.hash).toBe("#/manage");
  });

  test("a department viewer's entry opens the Overview's campaigns panel, its heading taking the focus", async () => {
    const { user } = await console_("#/trends", { body: LIST },
      { ...ANA, role: "dept_viewer", department_scope: "Finance" },
      { [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [] } });
    await waitFor(() => expect(bell()).toHaveAccessibleName(/new$/));
    await user.click(bell());
    await user.click(within(region()).getByRole("button", { name: /Invoice lure/ }));
    expect(window.location.hash).toBe("#/overview");
    await waitFor(() => expect(screen.getByRole("heading", { level: 2, name: "Campaigns" })).toHaveFocus());
  });

  test("a dialog opening closes it", async () => {
    const { user } = await console_("#/overview", { body: LIST }, ANA,
      { "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } });              // the palette's own read
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 6 new"));
    await user.click(bell());
    await user.keyboard("{Control>}k{/Control}");
    expect(region()).toBeNull();
  });

  test("no organisation open, no alerts", async () => {
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ "GET /api/v1/organisations": { body: [] } });
    render(<App />);
    await screen.findByRole("banner");
    expect(screen.queryByRole("button", { name: /^Campaign alerts/ })).toBeNull();
  });

  test("its look: under the button, never wider than the screen - across a phone's", () => {
    expect(rulesFor(".alerts-pop")).toMatch(/width:\s*min\(360px,\s*calc\(100vw - 32px\)\)/);
    // changed on purpose (A-1): across a phone's width from the foot of the actions' row - no longer fixed at 72 px
    expect(media("(max-width: 760px)")).toMatch(/\.alerts-pop \{\s*left:\s*0;\s*right:\s*0;\s*width:\s*auto;/);
    expect(rulesFor(".alerts-badge")).toMatch(/border-radius/);
  });
});

