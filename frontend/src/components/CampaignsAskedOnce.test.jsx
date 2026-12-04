// Phase 8's fix round, C-1 = A-2 = R-2 (the code, accessibility and React reviews of chat 53): a department viewer's
// Campaign alerts entry asks the Overview to take the focus to its campaigns heading once it is drawn (F9). The ask is
// ONE: the draw it was made for uses it up, and any other move drops it - so no later Overview (another visit, the
// next account at this tab, a redraw) moves the focus by itself. And as every focus move after a read (RL2): a person
// who moved the focus while the Overview was read keeps it where they put it. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { PRODUCT } from "../product.js";
import { LOGIN, accountBlock, deferred, fakeServer, inMinutes, sections, signIn, typeCode } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const CAMP = (id, name, submitted) => ({ campaign_id: id, name, vector: "credential_harvest", tier: 2, targets: 10,
  mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen: 0, department: null });
const SUMMARY = { employees: 12, scored: 10, campaigns: 2, band_distribution: { Low: 4, Moderate: 3, High: 2, Critical: 1 },
  mean_hrs: 41.5, max_hrs: 88.2, mean_susceptibility: 37.1, employees_with_breached_submission: 1,
  scope: { department: "Finance" }, scores_as_of: new Date().toISOString() };
const TREND = { points: [{ date: "2026-11-16", mean_hrs: 40, high_or_critical: 2, n: 10 },
  { date: "2026-11-23", mean_hrs: 41, high_or_critical: 3, n: 10 }] };
const VIEWER = { role: "dept_viewer", tenant_id: "t1", email: "dv@example.test", department_scope: "Finance" };
const h1 = () => screen.getByRole("heading", { level: 1 });
const campaignsHeading = () => screen.getByRole("heading", { level: 2, name: "Campaigns" });
const tab = (name) => within(sections()).getByRole("link", { name });
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });
// a moment for what a landed read starts: its draw, its effects
const settled = () => act(() => new Promise((resolve) => { setTimeout(resolve, 50); }));

async function console_(routes = {}, hash = "#/trends") {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(VIEWER);
  const server = fakeServer({ [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: [] },
    [`GET ${D}/campaigns`]: { body: [CAMP("c1", "Invoice lure", 2)] }, [`GET ${D}/trend`]: NOT_HERE,
    [`GET ${D}/employees`]: NOT_HERE,
    [`POST ${D}/campaigns/seen`]: { body: { status: "seen" } }, ...routes });   // opening marks what it shows (N1404)
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}
// the entry, as F9 built it: the region opened, the campaign's line pressed
async function entry(user) {
  await user.click(bell());
  await user.click(await within(region()).findByRole("button", { name: /Invoice lure/ }));
}
// a sign-out, then the next account's sign-in at this tab (an organisation administrator)
const NEXT = { role: "org_admin", tenant_id: "t1", email: "next@example.test", department_scope: null };
const NEXT_SIGNS_IN = { "POST /api/v1/auth/logout": { body: { status: "logged_out" } },
  "GET /api/v1/setup/status": { body: { needed: false } },
  [LOGIN]: { body: { next: "code", expires_at: inMinutes(5), email: NEXT.email } },
  "POST /api/v1/auth/login/code": { body: { ...NEXT, signed_in_until: inMinutes(480) } } };
async function nextSignsIn(user) {
  await user.type(await screen.findByLabelText("Email"), NEXT.email);
  await user.type(screen.getByLabelText("Password"), "a long passphrase here");
  await user.click(screen.getByRole("button", { name: "Sign in" }));
  await typeCode(user);
}

describe("a Campaign alerts entry's focus is asked once (C-1 = A-2 = R-2)", () => {
  test("an entry, then People, then the Overview: the Overview's name keeps the focus", async () => {
    const { user } = await console_();
    await entry(user);
    await waitFor(() => expect(campaignsHeading()).toHaveFocus());
    await user.click(tab("People"));
    await user.click(tab("Overview"));
    await screen.findByRole("heading", { level: 2, name: "Campaigns" });
    await settled();
    expect(h1()).toHaveTextContent("Overview");
    expect(h1()).toHaveFocus();
  });

  test("the next account signed in at this tab: its Overview never moves the focus by itself", async () => {
    const { user } = await console_(NEXT_SIGNS_IN);
    await entry(user);
    await waitFor(() => expect(campaignsHeading()).toHaveFocus());
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await nextSignsIn(user);
    await screen.findByRole("heading", { level: 2, name: "Campaigns" });
    await settled();
    expect(h1()).toHaveTextContent("Overview");
    expect(campaignsHeading()).not.toHaveFocus();
  });

  test("... nor when the entry's Overview was not drawn yet at the sign-out: a sign-in is another move", async () => {
    const late = deferred();
    const { server, user } = await console_({ ...NEXT_SIGNS_IN,
                                               [`GET ${D}/summary`]: [() => late.promise, { body: SUMMARY }] });
    await entry(user);
    await waitFor(() => expect(server.sent(`GET ${D}/summary`)).toHaveLength(1));
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    late.resolve({ body: SUMMARY });
    await nextSignsIn(user);
    await screen.findByRole("heading", { level: 2, name: "Campaigns" });
    await settled();
    expect(campaignsHeading()).not.toHaveFocus();
  });

  test("an entry the person left before its Overview was drawn: a later Overview does not take it", async () => {
    const late = deferred();
    const { server, user } = await console_({ [`GET ${D}/summary`]: [() => late.promise, { body: SUMMARY }] });
    await entry(user);
    await waitFor(() => expect(server.sent(`GET ${D}/summary`)).toHaveLength(1));
    await user.click(tab("People"));
    late.resolve({ body: SUMMARY });
    await user.click(tab("Overview"));
    await screen.findByRole("heading", { level: 2, name: "Campaigns" });
    await settled();
    expect(h1()).toHaveFocus();
  });

  test("used once: a later redraw of the same Overview leaves the focus where the person put it", async () => {
    const late = deferred();
    const { user } = await console_({ [`GET ${D}/trend`]: [NOT_HERE, () => late.promise] });
    await entry(user);
    await waitFor(() => expect(campaignsHeading()).toHaveFocus());
    // the sidebar's name: nothing there takes the focus - the page's body has it now
    await user.click(screen.getByText(PRODUCT));
    expect(document.body).toHaveFocus();
    late.resolve({ body: TREND });
    await screen.findByRole("heading", { level: 2, name: "Finance HRS trend" });
    await settled();
    expect(document.body).toHaveFocus();
  });

  test("the person moved the focus while the Overview was read: it stays where they put it (RL2) - and the ask is over",
    async () => {
      const late = deferred();
      const later = deferred();
      const { server, user } = await console_({ [`GET ${D}/summary`]: () => late.promise,
                                                 [`GET ${D}/trend`]: [NOT_HERE, () => later.promise] });
      await entry(user);
      await waitFor(() => expect(server.sent(`GET ${D}/summary`)).toHaveLength(1));
      await user.tab();
      const theirs = document.activeElement;
      expect(theirs).not.toBe(document.body);
      late.resolve({ body: SUMMARY });
      await screen.findByRole("heading", { level: 2, name: "Campaigns" });
      await settled();
      expect(theirs).toHaveFocus();
      // used up all the same: a later redraw (the trend landing) with the focus on the page's body takes nothing
      await user.click(screen.getByText(PRODUCT));
      expect(document.body).toHaveFocus();
      later.resolve({ body: TREND });
      await screen.findByRole("heading", { level: 2, name: "Finance HRS trend" });
      await settled();
      expect(document.body).toHaveFocus();
    });

  test("on the Overview already: nothing asked on its first draw, and each entry takes the focus there", async () => {
    const { user } = await console_({}, "#/overview");
    await screen.findByRole("heading", { level: 2, name: "Campaigns" });
    await settled();
    expect(campaignsHeading()).not.toHaveFocus();
    await entry(user);
    await waitFor(() => expect(campaignsHeading()).toHaveFocus());
    await user.click(screen.getByText(PRODUCT));
    await entry(user);
    await waitFor(() => expect(campaignsHeading()).toHaveFocus());
  });
});
