// Phase 8, RA16 (the accessibility review of 29 Nov, lead 13): axe on what it had never seen - each screen as a
// person meets it, FILLED: the Overview with its tiles, bands, heatmap, funnels and trend (and the note that the
// saved scores are old); Manage's five tabs with their lists, their row controls and their forms open; a person's
// drawer with each campaign's ladder and the trend; two dialogs; the phone's open drawer and the folded rail; the
// signed-out screens. What axe cannot judge in jsdom - contrast, target size, a scroll box's reach - test/axe.js
// says; contrast.test.js checks the colours. Only fetch and the window's width (matchMedia) are replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, test } from "vitest";
import App from "./App.jsx";
import { AXE_TEST_MS, expectAccessible } from "./test/axe.js";
import { LOGIN, fakeServer, inMinutes, sections, signIn } from "./test/server.js";
import { NOT_EXPLAINED, noExplanation } from "./test/explanation.js";
import { ALERT_JO } from "./test/signInCountries.jsx";
import { windowAt } from "./test/window.js";

const D = "/api/v1/tenants/t1/dashboard";
const M = "/api/v1/tenants/t1/manage";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const NEVER = () => new Promise(() => {});
const DAY = 24 * 3600_000;
const DASHBOARD_FAILS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE]));

// --- the Overview, filled ---
const SUMMARY = { employees: 12, scored: 10, campaigns: 2,
  band_distribution: { Low: 4, Moderate: 3, High: 2, Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2,
  mean_susceptibility: 37.1, employees_with_breached_submission: 1, scope: { department: null },
  scores_as_of: new Date(Date.now() - 5 * DAY).toISOString() };          // five days old: the note shows
const DEPARTMENTS = [
  { department: "Finance", employees: 4, mean_hrs: 52.3, band: "High", mean_susceptibility: 40.2, worst_hrs: 80.1 },
  { department: "Sales", employees: 1, mean_hrs: 20.4, band: "Low", mean_susceptibility: 12.0, worst_hrs: 20.4 },
];
const FUNNEL = (campaign_id, name, vector, opened) => ({ campaign_id, name, tier: 2, vector,
  created_at: "2026-11-01T09:00:00", targets: 10, opened, clicked: opened - 3, submitted: 2, downloaded: 1,
  reported: 1, mean_depth: 1.4, seen: 0, department: null });
const POINTS = [1, 2, 3, 4].map((i) => ({ date: `2026-11-0${i}`, mean_hrs: 40 + i, high_or_critical: 3, n: 10 }));

// --- Manage, filled ---
const CAMPAIGNS = [
  { id: "c1", name: "Invoice lure", tier: 2, attack_vector: "credential_harvest", status: "running",
    scheduled_at: null, external_ref: "17", created_at: "2026-11-01T09:00:00Z", targets: 10, events: 4, notice: null },
  { id: "c2", name: "Parcel notice", tier: 1, attack_vector: "link_only", status: "draft", scheduled_at: null,
    external_ref: null, created_at: "2026-11-02T09:00:00Z", targets: 0, events: 0,
    notice: "Its GoPhish campaign is gone - link another one." },
];
const PERSON = (id, full_name, active) => ({ id, full_name, email: `${id}@example.test`, department: "Finance",
  job_title: "Clerk", manager_email: null, seniority_level: "Staff", office_location: null, primary_tools: null,
  active });
const USERS = [
  { id: "u1", email: "admin@example.test", role: "org_admin", status: "active", department_scope: null,
    confirmed: true, two_step: true },                                            // the one signed in: no actions
  { id: "u2", email: "op@example.test", role: "operator", status: "invited", department_scope: null,
    confirmed: false, two_step: false },
  { id: "u3", email: "viewer@example.test", role: "dept_viewer", status: "active", department_scope: "Finance",
    confirmed: true, two_step: true },
  { id: "u4", email: "boss@example.test", role: "org_admin", status: "active", department_scope: null,
    confirmed: true, two_step: false },                                           // the super administrator's
];
const SCORING = { aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant", alpha_source: "tenant",
  default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] };
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
  portal_service_token_set: true };
const STATUS = { sources: [
  { source: "gophish", total_events: 12, events_24h: 3, last_event_at: new Date(Date.now() - 3600_000).toISOString(),
    event_types: { email_opened: 8, clicked_link: 4 } },
  { source: "beacon", total_events: 0, events_24h: 0, last_event_at: null, event_types: {} },
], linked_campaigns: 1, total_campaigns: 2, other_events: 0 };
const TOKEN = (id, name, extra = {}) => ({ id, name, scopes: ["events:write"], created_by: "admin@example.test",
  created_at: "2026-09-01T10:00:00Z", expires_at: "2027-09-01T10:00:00Z", last_used_at: null, revoked_at: null,
  status: "active", ...extra });
const GOPHISH = { configured: true, reachable: true, base_url: "https://127.0.0.1:3333", campaign_count: 2,
  api_key_set: true, verify_tls: false, verify_tls_override: false, source: "tenant" };
const MANAGE = {
  ...DASHBOARD_FAILS,
  [`GET ${M}/campaigns`]: { body: CAMPAIGNS },
  [`GET ${M}/employees`]: { body: [PERSON("e1", "Ana Lima", true), PERSON("e2", "Bo Chen", false)] },
  [`GET ${M}/users`]: { body: USERS },
  [`GET ${M}/settings`]: { body: SCORING },
  [`GET ${M}/sign-in-countries`]: { body: ALERT_JO },
  [`GET ${M}/integration`]: { body: INTEGRATION },
  [`GET ${M}/integration/status`]: { body: STATUS },
  [`GET ${M}/integration/entra/status`]: { body: { source: "tenant", ok: false, configured: true,
    error: "the directory did not answer", entra_tenant_id: "contoso.onmicrosoft.com", client_id_set: true,
    client_secret_set: true } },
  [`GET ${M}/integration/entra/preview`]: { body: { users: [{ full_name: "Ana Lima", email: "ana@example.test",
    department: "Finance", job_title: "Clerk", seniority_level: "Staff" }] } },
  [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
  [`GET ${M}/integration/gophish/campaigns`]: { body: [
    { id: 17, name: "Invoice lure", status: "In progress", stats: { opened: 3, clicked: 1, submitted: 0 },
      linked: true },
    { id: 21, name: "Old test", status: "Completed", stats: { opened: 1, clicked: 0, submitted: 0 }, linked: false },
  ] },
  [`GET ${M}/service-tokens`]: { body: [TOKEN("st1", "Nightly import", { last_used_at: "2026-10-08T22:15:00Z" }),
    TOKEN("st2", "Old linker", { revoked_at: "2026-09-20T08:00:00Z", status: "revoked" })] },
};
async function manage(tab) {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer(MANAGE);
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("link", { name: "Manage" }));
  await user.click(within(screen.getByRole("main")).getByRole("button", { name: tab }));
  return user;
}
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");

describe("axe on the Overview, filled", { timeout: AXE_TEST_MS }, () => {
  test("the tiles, the bands, the heatmap, two campaigns' funnels, the trend - and the note that the scores are old",
    async () => {
      signIn({ role: "org_admin", tenant_id: "t1" });
      fakeServer({ [`GET ${D}/summary`]: { body: SUMMARY }, [`GET ${D}/departments`]: { body: DEPARTMENTS },
                   [`GET ${D}/campaigns`]: { body: [FUNNEL("c1", "Invoice lure", "credential_harvest", 7),
                                                    FUNNEL("c2", "Parcel notice", "link_only", 5)] },
                   [`GET ${D}/trend`]: { body: { points: POINTS } } });
      render(<App />);
      await screen.findByText(/^These scores are \d+ days old\./);
      await screen.findByText("Trend as of today");
      await screen.findByText("Parcel notice");
      await screen.findByText("Sales");
      await expectAccessible(document);
    });
});

describe("axe on Manage, filled", { timeout: AXE_TEST_MS }, () => {
  test("Campaigns: the rows with their Status selects, a campaign's notice and Delete - and the new campaign's form",
    async () => {
      const user = await manage("Campaigns");
      await screen.findByRole("combobox", { name: "Status of Parcel notice" });
      await expectAccessible(document);
      await user.click(screen.getByRole("button", { name: "+ New campaign" }));
      await screen.findByRole("textbox", { name: "Name" });
      await expectAccessible(document);
    });

  test("Employees: an active and a departed person with their buttons - and the add and import forms", async () => {
    const user = await manage("Employees");
    await screen.findByRole("button", { name: "Reactivate: Bo Chen" });
    await expectAccessible(document);
    await user.click(screen.getByRole("button", { name: "+ Add employee" }));
    await screen.findByRole("textbox", { name: "Full name" });
    await expectAccessible(document);
    await user.click(screen.getByRole("button", { name: /Import CSV/ }));
    await screen.findByLabelText("CSV file of employees");
    await expectAccessible(document);
  });

  test("Users: every kind of row, one being edited, and the invitation form for a department viewer", async () => {
    const user = await manage("Users");
    await screen.findByText("Managed by the super administrator");
    await expectAccessible(document);
    const viewer = screen.getByRole("rowheader", { name: "viewer@example.test" }).closest("tr");
    await user.click(within(viewer).getByRole("button", { name: "Edit" }));
    await screen.findByRole("combobox", { name: "Role of viewer@example.test" });
    await screen.findByRole("textbox", { name: "Department of viewer@example.test" });
    await expectAccessible(document);
    await user.click(screen.getByRole("button", { name: "+ Invite user" }));
    await user.selectOptions(screen.getByRole("combobox", { name: "Role" }), "dept_viewer");
    await screen.findByRole("textbox", { name: "Department" });
    await expectAccessible(document);
  });

  test("Integration: the connection status, the directory, GoPhish with its campaigns, the secrets, the tokens",
    async () => {
      const user = await manage("Integration");
      await screen.findByText("events total - 3 in last 24h");
      await screen.findByRole("rowheader", { name: "Nightly import" });
      await screen.findByText(/^configured but not reachable/);
      await screen.findByText(/^connected to https:\/\/127\.0\.0\.1:3333/);
      await user.click(within(panelOf("GoPhish sync")).getByRole("button", { name: "Campaigns" }));
      await screen.findByText("Old test");
      await user.click(within(panelOf("Directory sync")).getByRole("button", { name: "Preview" }));
      await screen.findByText("Preview (first 1)");
      await expectAccessible(document);
    });

  test("Settings: the scoring model with its blend and the sign-in countries", async () => {
    await manage("Settings");
    await screen.findByRole("slider", { name: /^Blend alpha/ });
    await screen.findByRole("button", { name: "Save sign-in countries" });
    await expectAccessible(document);
  });
});

describe("axe on a person's drawer, filled", { timeout: AXE_TEST_MS }, () => {
  test("its score, each campaign's ladder of stages and the trend", async () => {
    const CAMPAIGN = (campaign_id, campaign_name, vector, reasons) => ({ campaign_id, campaign_name, tier: 2, vector,
      compromise_depth: 30, campaign_risk_severity: 41, campaign_risk_susceptibility: 30, penetration_ratio: 0.5,
      reported: false, breached: vector === "credential_harvest", reasons });
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({
      ...DASHBOARD_FAILS,
      [`GET ${D}/employees`]: { body: [{ employee_id: "e1", full_name: "Ana Lima", department: "Finance",
        job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20,
        campaigns_scored: 2 }] },
      [`GET ${D}/employees/e1`]: { body: { employee_id: "e1", full_name: "Ana Lima", email: "ana@example.test",
        department: "Finance", job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High",
        susceptibility_index: 30, org_risk: 20, summary: "Clicked twice in a month.", campaigns: [
          CAMPAIGN("c1", "Invoice lure", "credential_harvest", ["Opened the email", "Clicked the link"]),
          CAMPAIGN("c2", "Parcel notice", "link_only", ["Opened the email"]),
        ] } },
      [`GET ${D}/employees/e1/trend`]: { body: { employee_id: "e1", points: [{ date: "2026-11-01", hrs: 50 },
        { date: "2026-11-08", hrs: 62 }] } },
      ...noExplanation("t1", "e1"),
    });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog", { name: "Ana Lima" });
    await within(drawer).findByRole("heading", { name: "HRS trend - last 2 weeks" });
    await within(drawer).findAllByRole("list", { name: "Stages" });
    // 9b's parts are checked: the explanation read (Phase 9c, C4) fails here, so its new parts - Phase 10's to check
    // (A1) - draw only their one line
    await within(drawer).findByText(`Couldn't load how this score adds up: ${NOT_EXPLAINED}`);
    await expectAccessible(document);
  });
});

describe("axe on two dialogs", { timeout: AXE_TEST_MS }, () => {
  test("\"Mark as reviewed?\" over To review", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({ ...DASHBOARD_FAILS, "GET /api/v1/review": { body: { entries: [{ id: "e1",
      account: "ana@example.test", role: "operator", organisation: "Contoso", kind: "copied_device", high: true,
      app: "console", browser: "Firefox", network: "203.0.113.0/24", at: "2026-10-28T08:15:00Z", count: 1,
      reviewed_at: null, reviewed_by: null, note: null }] } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "To review" }));
    await user.click(await screen.findByRole("button", { name: "Mark reviewed" }));
    await screen.findByRole("dialog", { name: "Mark as reviewed?" });
    await expectAccessible(document);
  });

  test("\"Reset two-step sign-in?\" over Users", async () => {
    const user = await manage("Users");
    const viewer = (await screen.findByRole("rowheader", { name: "viewer@example.test" })).closest("tr");
    await user.click(within(viewer).getByRole("button", { name: "Reset two-step sign-in" }));
    await screen.findByRole("dialog", { name: "Reset two-step sign-in for viewer@example.test?" });
    await expectAccessible(document);
  });
});

describe("axe on the shell's other states", { timeout: AXE_TEST_MS }, () => {
  test("a phone's open drawer", async () => {
    windowAt(375);
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer(DASHBOARD_FAILS);
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Menu" }));
    await screen.findByRole("button", { name: "Close menu" });
    await expectAccessible(document);
  });

  test("the folded rail", async () => {
    windowAt(900);
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer(DASHBOARD_FAILS);
    render(<App />);
    await screen.findByRole("button", { name: "Expand sidebar" });
    await screen.findByText(/Couldn't load overview/);
    await expectAccessible(document);
  });
});

describe("axe on the signed-out screens", { timeout: AXE_TEST_MS }, () => {
  const SET_UP = { "GET /api/v1/setup/status": { body: { needed: false } } };
  const atStep = async (next, routes) => {
    fakeServer({ ...SET_UP, [LOGIN]: { body: { next, expires_at: inMinutes(5), email: "op@example.test" } },
                 ...routes });
    render(<App />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "op@example.test");
    await user.type(screen.getByLabelText("Password"), "a long passphrase here");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    return user;
  };

  test("a sign-in the server ended", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
    fakeServer({ ...SET_UP, [`GET ${D}/summary`]: [{ status: 401, body: { code: "idle",
      detail: "You were signed out after 30 minutes without activity. Sign in again." } }, NEVER],
                 [`GET ${D}/departments`]: NEVER, [`GET ${D}/campaigns`]: NEVER, [`GET ${D}/trend`]: NEVER });
    render(<App />);
    await screen.findByRole("heading", { name: "Signed out after inactivity" });
    await expectAccessible(document);
  });

  test("Forgot password", async () => {
    fakeServer(SET_UP);
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Forgot password?" }));
    await screen.findByRole("heading", { name: "Forgot your password?" });
    await expectAccessible(document);
  });

  test("the code step", async () => {
    await atStep("code");
    await screen.findByLabelText("Code from your authenticator app");
    await expectAccessible(document);
  });

  test("setting two-step sign-in up, with its QR code", async () => {
    await atStep("set_up", { "POST /api/v1/auth/totp/start": { body: { secret: "JBSW Y3DP EHPK 3PXP",
      uri: "otpauth://totp/x", qr: ["101", "010", "111"] } } });
    await screen.findByRole("img", { name: /^QR code with this account's key/ });
    await expectAccessible(document);
  });

  test("the first-run set-up", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: true } } });
    render(<App />);
    await screen.findByRole("heading", { name: "Set up PhishAwareness" });
    await expectAccessible(document);
  });

  test("an account link's page", async () => {
    fakeServer({ "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
      organisation: "Northwind Traders", expires_at: "2026-10-01T09:30:00Z" } } });
    render(<App initialLink="violet-harbor-ceramic-47" />);
    await screen.findByLabelText("New password");
    await expectAccessible(document);
  });

  test("a server that could not be asked", async () => {
    fakeServer({ "GET /api/v1/setup/status": { status: 503, body: { detail: "The server is starting." } } });
    render(<App />);
    await screen.findByRole("heading", { name: "Could not check the server" });
    await expectAccessible(document);
  });

  test("a department viewer with no department", async () => {
    signIn({ role: "dept_viewer", tenant_id: "t1", email: "viewer@example.test", department_scope: null });
    fakeServer({});
    render(<App />);
    await screen.findByRole("heading", { name: "No department yet" });
    await expectAccessible(document);
  });
});
