// Phase 8, O3 - the console's final accessibility pass (the plan: "axe on every screen in both palettes"). axe-core
// checks every view and every dialog of the console as it is drawn, with what it holds, in the dark palette and the
// light: the sign-in card; the Overview, People (two rows chosen - its selection bar - and the toast with Undo and
// Dismiss), Trends, Manage's five tabs, To review, Account and Organisations - and a department viewer's views;
// Campaign alerts open, the notice line; the palette with its results, "Still there?", the code to go on, Forget this
// device?, Report a sign-in that wasn't you?, Mark as reviewed?, Allow until, Remove this allowance?, Reset two-step
// sign-in?, a campaign's Edit, a person's drawer, the phone's open drawer and the folded rail. jsdom draws no colour:
// what a green run here cannot judge (contrast, a target's size, a scroll box's reach) test/axe.js says;
// contrast.test.js checks both palettes' colours, and the browser look the rest. The palette is the one a person chose
// (`phish_console_theme`), set on the page as main.jsx does (showTheme). Real timers throughout (axe waits on its own).
// Only fetch, the window's width (matchMedia) and the browser's file hand-over are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { THEME_KEY, showTheme } from "./theme.js";
import { AXE_TEST_MS, expectAccessible } from "./test/axe.js";
import { accountBlock, fakeServer, sections, signIn } from "./test/server.js";
import { NOT_EXPLAINED, noExplanation } from "./test/explanation.js";
import { ALERT_JO } from "./test/signInCountries.jsx";
import { windowAt } from "./test/window.js";

const D = "/api/v1/tenants/t1/dashboard";
const M = "/api/v1/tenants/t1/manage";
const AT = "2026-11-18T08:15:00Z";
const ADMIN = { role: "org_admin", tenant_id: "t1", email: "admin@example.test", department_scope: null };
const VIEWER = { role: "dept_viewer", tenant_id: "t1", email: "viewer@example.test", department_scope: "Finance" };
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const PALETTES = ["dark", "light"];

// --- the dashboard, filled ---
const SUMMARY = (department = null) => ({ employees: 12, scored: 10, campaigns: 2,
  band_distribution: { Low: 4, Moderate: 3, High: 2, Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2,
  mean_susceptibility: 37.1, employees_with_breached_submission: 1, scope: { department },
  scores_as_of: new Date().toISOString() });
const DEPARTMENTS = [{ department: "Finance", employees: 4, mean_hrs: 52.3, band: "High", worst_hrs: 80.1 },
                     { department: "Sales", employees: 1, mean_hrs: 20.4, band: "Low", worst_hrs: 20.4 }];
const CAMPAIGN = (id, name, submitted, department = null) => ({ campaign_id: id, name, vector: "credential_harvest",
  tier: 2, targets: 10, mean_depth: 1.4, opened: 7, clicked: 4, submitted, reported: 1, seen: 0, department });
const POINTS = Array.from({ length: 10 }, (_, i) => ({ date: `2026-11-${String(i + 1).padStart(2, "0")}`,
  mean_hrs: 40 + i, high_or_critical: 3, n: 10 }));
const ROW = (id, name) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 });
const DASHBOARD = (tid = "t1", department = null) => ({
  [`GET /api/v1/tenants/${tid}/dashboard/summary`]: { body: SUMMARY(department) },
  [`GET /api/v1/tenants/${tid}/dashboard/departments`]: { body: department ? [DEPARTMENTS[0]] : DEPARTMENTS },
  [`GET /api/v1/tenants/${tid}/dashboard/campaigns`]: { body: [CAMPAIGN("c1", "Invoice lure", 2, department),
                                                              CAMPAIGN("c2", "Parcel notice", 1, department)] },
  [`GET /api/v1/tenants/${tid}/dashboard/trend`]: { body: { points: POINTS } },
  [`GET /api/v1/tenants/${tid}/dashboard/employees`]: { body: [ROW("e1", "Ana Lima"), ROW("e2", "Bo Chen")] },
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] },
  [`POST /api/v1/tenants/${tid}/dashboard/campaigns/seen`]: { body: { status: "seen" } },     // Campaign alerts' mark
});

// --- Manage, filled (AxeFilled.test.jsx's rows, fewer) ---
const MANAGE = {
  [`GET ${M}/campaigns`]: { body: [{ id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest",
    status: "running", scheduled_at: null, external_ref: "17", created_at: AT, targets: 10, events: 4,
    notice: null }] },
  [`GET ${M}/employees`]: { body: [{ id: "e1", full_name: "Ana Lima", email: "ana@example.test", department: "Finance",
    job_title: "Clerk", manager_email: null, seniority_level: "Staff", office_location: null, primary_tools: null,
    active: true }] },
  [`GET ${M}/users`]: { body: [
    { id: "u1", email: "admin@example.test", role: "org_admin", status: "active", department_scope: null,
      confirmed: true, two_step: true },
    { id: "u3", email: "viewer@example.test", role: "dept_viewer", status: "active", department_scope: "Finance",
      confirmed: true, two_step: true }] },
  [`GET ${M}/settings`]: { body: { aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant",
    alpha_source: "tenant", default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak",
    "blend"] } },
  [`GET ${M}/sign-in-countries`]: { body: ALERT_JO },
  [`GET ${M}/integration`]: { body: { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
    beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
    portal_service_token_set: true } },
  [`GET ${M}/integration/status`]: { body: { sources: [{ source: "gophish", total_events: 12, events_24h: 3,
    last_event_at: AT, event_types: { email_opened: 8 } }], linked_campaigns: 1, total_campaigns: 1,
    other_events: 0 } },
  [`GET ${M}/integration/entra/status`]: { body: { source: "tenant", ok: true, configured: true, error: "",
    entra_tenant_id: "contoso.onmicrosoft.com", client_id_set: true, client_secret_set: true } },
  [`GET ${M}/integration/gophish/status`]: { body: { configured: true, reachable: true,
    base_url: "https://127.0.0.1:3333", campaign_count: 1, api_key_set: true, verify_tls: false,
    verify_tls_override: false, source: "tenant" } },
  [`GET ${M}/integration/gophish/campaigns`]: { body: [{ id: 17, name: "Invoice lure", status: "In progress",
    stats: { opened: 3, clicked: 1, submitted: 0 }, linked: true }] },
  [`GET ${M}/service-tokens`]: { body: [{ id: "st1", name: "Nightly import", scopes: ["events:write"],
    created_by: "admin@example.test", created_at: AT, expires_at: "2027-09-01T10:00:00Z", last_used_at: null,
    revoked_at: null, status: "active" }] },
};
// each tab, its address, and what says it is loaded - its own rows or controls (C56-5): its check runs on them, never
// on "Loading..." (Employees and Users draw their heading at once, before their read answers)
const MANAGE_TABS = [
  ["Campaigns", "#/manage", () => screen.findByRole("rowheader", { name: "Invoice lure" })],
  ["Employees", "#/manage?tab=roster", () => screen.findByRole("rowheader", { name: "Ana Lima" })],
  ["Users", "#/manage?tab=users", () => screen.findByRole("rowheader", { name: "viewer@example.test" })],
  ["Integration", "#/manage?tab=integration", async () => {
    await screen.findByRole("rowheader", { name: "Nightly import" });
    await screen.findByText("connected - directory reachable");
    await screen.findByText(/^connected to https:\/\/127\.0\.0\.1:3333/);
  }],
  ["Settings", "#/manage?tab=settings", async () => {
    await screen.findByRole("slider", { name: /^Blend alpha/ });
    await screen.findByRole("button", { name: "Save sign-in countries" });
  }],
];

// --- To review and Account, filled ---
const US = { code: "US", name: "United States (US)" };
const ENTRY = (id, kind, extra = {}) => ({ id, account: "ana@example.test", role: "operator", organisation: "Contoso",
  kind, high: true, app: "console", browser: "Firefox", network: "3.200.1.0/24", at: AT, count: 1, reviewed_at: null,
  reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [], ...extra });
const REVIEW = { "GET /api/v1/review": { body: { entries: [
  ENTRY("r1", "blocked_country", { allowances: [{ id: "a1", scope: "listed", countries: ["US"],
    until: "2026-12-25T23:00:00Z", granted_by: "boss@example.test" }] }),
  ENTRY("r2", "copied_device", { country: null })] } } };
const SECURITY = { "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
  "GET /api/v1/security": { body: {
    sessions: [{ id: "s1", app: "console", this_one: true, browser: "Firefox", network: "203.0.113.0/24",
                 signed_in_at: AT, last_seen_at: AT },
               { id: "s2", app: "portal", this_one: false, browser: "Edge", network: "198.51.100.0/24",
                 signed_in_at: AT, last_seen_at: AT }],
    unfinished: [{ id: "s3", browser: null, network: null, started_at: AT }],
    devices: [{ id: "d1", browser: "Firefox", network: "203.0.113.0/24", first_seen_at: AT, last_seen_at: AT }],
    sign_ins: [{ browser: "Firefox", network: "203.0.113.0/24", at: AT, ended: null }],
    events: [{ kind: "new_device", browser: "Firefox", network: "203.0.113.0/24", at: AT, count: 1 }],
    wrong_passwords: [{ browser: "curl", network: "192.0.2.0/24", at: AT, count: 7 }] } } };

let files;
beforeEach(() => {
  files = [];
  vi.spyOn(URL, "createObjectURL").mockImplementation((blob) => { files.push(blob); return `blob:${files.length}`; });
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
});
afterEach(() => vi.restoreAllMocks());

// the console in `palette`, signed in as `profile`, at `hash`
async function console_(palette, profile, routes, hash = "#/overview") {
  localStorage.setItem(THEME_KEY, palette);
  showTheme();                                              // as main.jsx does before the first draw
  window.history.replaceState(null, "", `/${hash}`);
  signIn(profile);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer(routes);
  render(<App />);
  await screen.findByRole("banner");
  expect(document.documentElement.dataset.theme).toBe(palette);
  return { server, user: userEvent.setup() };
}
const go = (user, name) => user.click(within(sections()).getByRole("link", { name }));

describe.each(PALETTES)("axe on every screen - the %s palette (O3)", { timeout: AXE_TEST_MS }, (palette) => {
  test("the sign-in card", async () => {
    localStorage.setItem(THEME_KEY, palette);
    showTheme();
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByRole("heading", { name: "Sign in" });
    expect(document.documentElement.dataset.theme).toBe(palette);
    await expectAccessible(document);
  });

  test("the Overview, filled", async () => {
    await console_(palette, ADMIN, DASHBOARD());
    await screen.findByText("Parcel notice");
    await screen.findByText("Sales");
    await expectAccessible(document);
  });

  test("People: its rows, two chosen (the selection bar), then a filter's toast with Undo and Dismiss", async () => {
    const { user } = await console_(palette, ADMIN, DASHBOARD(), "#/people");
    await user.click(await screen.findByRole("checkbox", { name: "Select Ana Lima" }));
    await user.click(screen.getByRole("checkbox", { name: "Select Bo Chen" }));
    await screen.findByText("2 selected");                                   // the selection bar's count
    await expectAccessible(document);
    await user.selectOptions(screen.getByRole("combobox", { name: "Band" }), "High");
    await screen.findByRole("button", { name: /^Undo/ });
    await expectAccessible(document);
  });

  test("Trends, filled - its range and the weeks' table", async () => {
    const { user } = await console_(palette, ADMIN, DASHBOARD(), "#/trends");
    await screen.findByText("Mean HRS now");
    await user.click(screen.getByRole("button", { name: /^Show all/ }));
    await expectAccessible(document);
  });

  // one test for each of Manage's five tabs, so a slow one names itself (C56-5): opened by its address, checked once
  // it is loaded - its own rows there and no part of it still loading
  test.each(MANAGE_TABS)("Manage: %s, filled", async (tab, hash, loaded) => {
    await console_(palette, ADMIN, { ...DASHBOARD(), ...MANAGE }, hash);
    await waitFor(() => expect(within(screen.getByRole("main")).getByRole("button", { name: tab }))
      .toHaveAttribute("aria-current", "true"));
    await loaded();
    await waitFor(() => expect(screen.getByRole("main").querySelector(".spinner")).toBeNull());
    await expectAccessible(document);
  });

  test("To review: an entry Block stopped, with its allowance, and a copied device", async () => {
    await console_(palette, ADMIN, { ...DASHBOARD(), ...REVIEW }, "#/review");
    await screen.findByRole("button", { name: "Allow until" });
    await expectAccessible(document);
  });

  test("Account: the security page's six lists and the two-step panel", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(), ...SECURITY });
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await screen.findByRole("heading", { name: "Two-step sign-in" });
    await screen.findByRole("button", { name: "Forget" });
    await expectAccessible(document);
  });

  test("Organisations - a super administrator's", async () => {
    await console_(palette, OWNER, { "GET /api/v1/organisations": { body: [
      { id: "o1", name: "Contoso", created_at: AT, users: 2, invited: 1, employees: 12 },
      { id: "o2", name: "Fabrikam", created_at: AT, users: 1, invited: 0, employees: 3 }] } }, "#/organisations");
    await screen.findByRole("rowheader", { name: "Contoso" });
    await expectAccessible(document);
  });

  test("a department viewer's Overview, People and Trends", async () => {
    const { user } = await console_(palette, VIEWER, DASHBOARD("t1", "Finance"));
    await screen.findByText("Parcel notice");
    await expectAccessible(document);
    await go(user, "People");
    await screen.findByRole("button", { name: "Ana Lima" });
    await expectAccessible(document);
    await go(user, "Trends");
    await screen.findByText("Mean HRS now");
    await expectAccessible(document);
  });

  test("Campaign alerts open, with its entries", async () => {
    const { user } = await console_(palette, ADMIN, DASHBOARD());
    await waitFor(() => expect(screen.getByRole("button", { name: /^Campaign alerts/ }))
      .toHaveAccessibleName("Campaign alerts, 3 new"));
    await user.click(screen.getByRole("button", { name: /^Campaign alerts/ }));
    await screen.findByRole("region", { name: "Campaign alerts" });
    await expectAccessible(document);
  });

  test("the notice line: a Recompute that failed, with its Dismiss", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(),
      "POST /api/v1/tenants/t1/recompute": { status: 503, body: { detail: "The server is busy." } } });
    await user.click(await screen.findByRole("button", { name: /Recompute/ }));
    await screen.findByText("Recompute failed: The server is busy.", { selector: ".main .banner" });   // seen
    await expectAccessible(document);
  });

  test("the command palette with its results", async () => {
    const { user } = await console_(palette, ADMIN, DASHBOARD());
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    const palette_ = await screen.findByRole("dialog", { name: "Search the console" });
    await user.type(within(palette_).getByRole("combobox"), "a");
    await within(palette_).findByRole("option", { name: /Ana Lima/ });
    await expectAccessible(document);
  });

  test("\"Still there?\"", async () => {
    const now = Date.now();
    const at = (ms) => new Date(now + ms).toISOString();
    await console_(palette, ADMIN, { ...DASHBOARD(), "GET /api/v1/auth/session": { body: { ...ADMIN,
      signed_in_until: at(8 * 3600_000), idle_until: at(60_000), now: at(0) } } });
    await screen.findByRole("alertdialog", { name: "Still there?" });
    await expectAccessible(document);
  });

  test("the code to go on, from a network the sign-in has not used", async () => {
    await console_(palette, ADMIN, { ...DASHBOARD(), [`GET ${D}/summary`]: { status: 401, body: {
      detail: "This sign-in is being used from a network it has not used before. Type the code from your "
        + "authenticator app to go on.", code: "confirm_again" } } });
    await screen.findByRole("dialog", { name: "Type your code to go on" });
    await expectAccessible(document);
  });

  test("Forget this device? and Report a sign-in that wasn't you? over Account", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(), ...SECURITY });
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Forget" }));
    await screen.findByRole("dialog", { name: "Forget this device?" });
    await expectAccessible(document);
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "This wasn't me" }));
    await screen.findByRole("dialog", { name: "Report a sign-in that wasn't you?" });
    await expectAccessible(document);
  });

  test("Mark as reviewed?, Allow until and Remove this allowance? over To review", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(), ...REVIEW, [`GET ${M}/sign-in-countries`]: {
      body: ALERT_JO } }, "#/review");
    const row = (await screen.findByRole("button", { name: "Allow until" })).closest("li");
    await user.click(within(row).getByRole("button", { name: "Mark reviewed" }));
    await screen.findByRole("dialog", { name: "Mark as reviewed?" });
    await expectAccessible(document);
    await user.keyboard("{Escape}");
    await user.click(within(row).getByRole("button", { name: "Allow until" }));
    await screen.findByRole("dialog", { name: "Allow sign-ins from outside the trusted countries?" });
    await expectAccessible(document);
    await user.keyboard("{Escape}");
    await user.click(within(row).getByRole("button", { name: "Remove" }));
    await screen.findByRole("dialog", { name: "Remove this allowance?" });
    await expectAccessible(document);
  });

  test("Reset two-step sign-in? over Users", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(), ...MANAGE }, "#/manage?tab=users");
    const viewer = (await screen.findByRole("rowheader", { name: "viewer@example.test" })).closest("tr");
    await user.click(within(viewer).getByRole("button", { name: "Reset two-step sign-in" }));
    await screen.findByRole("dialog", { name: "Reset two-step sign-in for viewer@example.test?" });
    await expectAccessible(document);
  });

  test("a campaign's Edit over Manage's campaigns", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(), ...MANAGE }, "#/manage");
    await user.click(await screen.findByRole("button", { name: "Edit" }));
    await screen.findByRole("dialog", { name: 'Edit "Invoice lure"' });
    await expectAccessible(document);
  });

  test("a person's drawer over People", async () => {
    const { user } = await console_(palette, ADMIN, { ...DASHBOARD(),
      [`GET ${D}/employees/e1`]: { body: { employee_id: "e1", full_name: "Ana Lima", email: "ana@example.test",
        department: "Finance", job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High",
        susceptibility_index: 30, org_risk: 20, summary: "Clicked twice in a month.", campaigns: [] } },
      [`GET ${D}/employees/e1/trend`]: { body: { employee_id: "e1", points: [] } }, ...noExplanation("t1", "e1") },
    "#/people");
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog", { name: "Ana Lima" });
    // 9b's parts are checked: the explanation read (Phase 9c, C4) fails here, so its new parts - Phase 10's to check
    // (A1) - draw only their one line
    await within(drawer).findByText(`Couldn't load how this score adds up: ${NOT_EXPLAINED}`);
    await expectAccessible(document);
  });

  test("the phone's open drawer", async () => {
    windowAt(375);
    const { user } = await console_(palette, ADMIN, DASHBOARD());
    await user.click(screen.getByRole("button", { name: "Menu" }));
    await screen.findByRole("button", { name: "Close menu" });
    await expectAccessible(document);
  });

  test("the folded rail", async () => {
    windowAt(900);
    await console_(palette, ADMIN, DASHBOARD());
    await screen.findByRole("button", { name: "Expand sidebar" });
    await expectAccessible(document);
  });
});
