// Phase 8, RA15 (the accessibility review of 29 Nov): a control that is busy keeps the keyboard focus, and what
// Manage and Integration answer is heard. FX9's rule, as Users, Organisations and the service tokens keep it: while
// its request is on its way a control is `aria-disabled` - never `disabled`, which drops the focus to the page body -
// its handler refuses a second press, and it says what it is doing in words ("Deleting...", never "..."). A
// control that goes with its row or its form sends the focus to what tells the outcome. The outcome and the errors
// are said by regions present from the start (`role="status"`, `role="alert"`). The Campaigns' Status select keeps
// the focus too: it shows the status being saved, and a change made meanwhile is refused. Only fetch and the
// browser's own "are you sure?" are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { declsOf, outside } from "../test/css.js";
import { answerSecret, typeOwnCode } from "../test/ownCode.js";
import { deferred, fakeServer, signIn } from "../test/server.js";
import { setting } from "../test/signInCountries.jsx";
import Integration from "./Integration.jsx";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";
import ManageSettings from "./ManageSettings.jsx";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";
import StatusPanel from "./integration/StatusPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const REFUSED = { status: 409, body: { detail: "The server refused it in this test." } };
const NEVER = () => new Promise(() => {});
const CAMPAIGN = (id, name, extra = {}) => ({ id, name, tier: 2, attack_vector: "credential_harvest",
  status: "running", scheduled_at: null, external_ref: null, created_at: "2026-11-01T09:00:00Z", targets: 10, events: 4,
  notice: null, ...extra });
const CAMPAIGNS = [CAMPAIGN("c1", "Invoice lure"), CAMPAIGN("c2", "Parcel notice", { status: "draft" })];
const PERSON = (id, full_name, active = true) => ({ id, full_name, email: `${id}@example.test`, department: "Finance",
  job_title: "Clerk", manager_email: null, seniority_level: "Staff", office_location: null, primary_tools: null,
  active });
const PEOPLE = [PERSON("e1", "Ana Lima"), PERSON("e2", "Bo Chen", false)];
const SCORING = { aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant", alpha_source: "tenant",
  default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] };
const STATUS = { sources: [{ source: "gophish", total_events: 12, events_24h: 3, last_event_at: null,
  event_types: {} }], linked_campaigns: 1, total_campaigns: 2, other_events: 0 };
const ENTRA = { source: "tenant", ok: false, configured: true, error: "", entra_tenant_id: "contoso.onmicrosoft.com",
  client_id_set: true, client_secret_set: true };
const GOPHISH = { configured: true, reachable: true, base_url: "https://127.0.0.1:3333", campaign_count: 2,
  api_key_set: true, verify_tls: true, verify_tls_override: null, source: "tenant" };
const GP_CAMPAIGNS = [{ id: 17, name: "Invoice lure", status: "In progress",
  stats: { opened: 3, clicked: 1, submitted: 0 }, linked: true }];
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/webhook", beacon_url: "http://api.test/beacon",
  webhook_secret_set: true, ingest_token_set: false, portal_service_token_set: true };

// busy as FX9 says: still focusable - aria-disabled, never disabled
function busy(el) {
  expect(el).toHaveAttribute("aria-disabled", "true");
  expect(el).not.toBeDisabled();
}
const rowOf = (text) => screen.getByText(text).closest("tr");
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");
const sure = () => vi.stubGlobal("confirm", () => true);

// A press whose request is held open: the control says what it does, keeps the focus, and a second press sends
// nothing more.
async function pressHeld({ routes = {}, view, before = async () => {}, control, request, first, working }) {
  const held = deferred();
  const server = fakeServer({ ...routes, [request]: first ? [first, () => held.promise] : () => held.promise });
  render(view);
  const user = userEvent.setup();
  await before(user);
  const pressing = await control();
  const earlier = server.sent(request).length;       // a first read of the same address (a Refresh, a Test)
  await user.click(pressing);
  const now = await screen.findByRole(working.role || "button", { name: working.name });
  busy(now);
  expect(now).toHaveFocus();
  await user.click(now);
  expect(server.sent(request)).toHaveLength(earlier + 1);
  return { held, server, user, now };
}

describe("a busy control keeps the focus: aria-disabled, never disabled - a second press sends nothing more", () => {
  const overview = () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    return Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE]));
  };
  test("Export, in the top bar", async () => {
    await pressHeld({ routes: overview(), view: <App />, request: `GET ${M}/export/employees.csv`,
      control: () => screen.findByRole("button", { name: "Export" }), working: { name: "Exporting..." } });
  });
  test("Recompute, in the top bar", async () => {
    await pressHeld({ routes: overview(), view: <App />, request: "POST /api/v1/tenants/t1/recompute",
      control: () => screen.findByRole("button", { name: "Recompute" }), working: { name: "Recomputing..." } });
  });

  test("a campaign's Delete - and every other row control waits with it", async () => {
    sure();
    await pressHeld({ routes: { [`GET ${M}/campaigns`]: { body: CAMPAIGNS } },
      view: <main><ManageCampaigns tenantId="t1" /></main>, request: `DELETE ${M}/campaigns/c1`,
      control: async () => within((await screen.findByText("Invoice lure")).closest("tr"))
        .getByRole("button", { name: "Delete" }),
      working: { name: "Deleting..." } });
    busy(within(rowOf("Parcel notice")).getByRole("button", { name: "Delete" }));
    for (const name of ["Status of Invoice lure", "Status of Parcel notice"]) busy(screen.getByRole("combobox", { name }));
  });
  test("a new campaign's Create", async () => {
    await pressHeld({ routes: { [`GET ${M}/campaigns`]: { body: CAMPAIGNS } },
      view: <main><ManageCampaigns tenantId="t1" /></main>, request: `POST ${M}/campaigns`,
      before: async (user) => {
        await user.click(await screen.findByRole("button", { name: "+ New campaign" }));
        await user.type(screen.getByRole("textbox", { name: "Name" }), "Q1 test");
      },
      control: () => screen.getByRole("button", { name: "Create campaign" }), working: { name: "Creating..." } });
  });

  const roster = { [`GET ${M}/employees`]: { body: PEOPLE } };
  test("an employee's Mark departed - and the row's Remove waits with it", async () => {
    sure();
    await pressHeld({ routes: roster, view: <main><ManageRoster tenantId="t1" /></main>,
      request: `PATCH ${M}/employees/e1`,
      control: () => screen.findByRole("button", { name: "Mark departed: Ana Lima" }),
      working: { name: "Marking departed...: Ana Lima" } });
    busy(within(rowOf("Ana Lima")).getByRole("button", { name: "Remove" }));
    busy(screen.getByRole("button", { name: "Reactivate: Bo Chen" }));
  });
  test("an employee's Reactivate", async () => {
    await pressHeld({ routes: roster, view: <main><ManageRoster tenantId="t1" /></main>,
      request: `PATCH ${M}/employees/e2`,
      control: () => screen.findByRole("button", { name: "Reactivate: Bo Chen" }),
      working: { name: "Reactivating...: Bo Chen" } });
  });
  test("an employee's Remove", async () => {
    sure();
    await pressHeld({ routes: roster, view: <main><ManageRoster tenantId="t1" /></main>,
      request: `DELETE ${M}/employees/e1`,
      control: async () => within((await screen.findByText("Ana Lima")).closest("tr"))
        .getByRole("button", { name: "Remove" }),
      working: { name: "Removing..." } });
  });
  test("a new employee's Add", async () => {
    await pressHeld({ routes: roster, view: <main><ManageRoster tenantId="t1" /></main>,
      request: `POST ${M}/employees`,
      before: async (user) => {
        await user.click(await screen.findByRole("button", { name: "+ Add employee" }));
        for (const [name, text] of [["Full name", "Cy Diaz"], ["Email", "cy@example.test"],
                                    ["Department", "Sales"], ["Job title", "Clerk"]]) {
          await user.type(screen.getByRole("textbox", { name }), text);
        }
      },
      control: () => screen.getByRole("button", { name: "Add employee" }), working: { name: "Adding..." } });
  });
  test("a roster's Import", async () => {
    await pressHeld({ routes: roster, view: <main><ManageRoster tenantId="t1" /></main>,
      request: `POST ${M}/employees/import`,
      before: async (user) => {
        await user.click(await screen.findByRole("button", { name: /Import CSV/ }));
        await user.upload(screen.getByLabelText("CSV file of employees"),
                          new File(["full_name,email\n"], "people.csv", { type: "text/csv" }));
      },
      control: () => screen.getByRole("button", { name: "Import" }), working: { name: "Importing..." } });
  });

  const settings = () => {
    signIn({ role: "org_admin" });
    return { [`GET ${M}/settings`]: { body: SCORING }, [`GET ${M}/sign-in-countries`]: { body: setting() } };
  };
  test("the scoring model's Save", async () => {
    await pressHeld({ routes: settings(), view: <main><ManageSettings tenantId="t1" role="org_admin" /></main>,
      request: `PATCH ${M}/settings`,
      before: async (user) => user.click(await screen.findByRole("radio", { name: /^Peak/ })),
      control: () => screen.getByRole("button", { name: "Save" }), working: { name: "Saving..." } });
  });
  test("the scoring model's Recompute now", async () => {
    await pressHeld({ routes: settings(), view: <main><ManageSettings tenantId="t1" role="org_admin" /></main>,
      request: "POST /api/v1/tenants/t1/recompute",
      control: () => screen.findByRole("button", { name: "Recompute now" }), working: { name: "Recomputing..." } });
  });

  test("the connection status's Refresh", async () => {
    await pressHeld({ view: <main><StatusPanel tenantId="t1" /></main>, request: `GET ${M}/integration/status`,
      first: { body: STATUS }, before: () => screen.findByText(/events total/),
      control: () => screen.getByRole("button", { name: "Refresh" }), working: { name: "Refreshing..." } });
  });

  const directory = { [`GET ${M}/integration/entra/status`]: { body: ENTRA } };
  test("the directory's Preview - and its two sources wait with it", async () => {
    const { server, user } = await pressHeld({ routes: directory,
      view: <main><DirectoryPanel tenantId="t1" role="org_admin" /></main>,
      request: `GET ${M}/integration/entra/preview`,
      control: () => screen.findByRole("button", { name: "Preview" }), working: { name: "Loading preview..." } });
    const ldap = screen.getByRole("button", { name: "On-prem AD (LDAP)" });
    busy(ldap);
    await user.click(ldap);
    expect(server.sent(`GET ${M}/integration/ldap/status`)).toHaveLength(0);
  });
  test("the directory's Import users", async () => {
    sure();
    await pressHeld({ routes: directory, view: <main><DirectoryPanel tenantId="t1" role="org_admin" /></main>,
      request: `POST ${M}/integration/entra/sync`,
      control: () => screen.findByRole("button", { name: "Import users" }), working: { name: "Importing..." } });
  });
  test("the directory's Save & test", async () => {
    await pressHeld({ routes: directory, view: <main><DirectoryPanel tenantId="t1" role="org_admin" /></main>,
      request: `POST ${M}/integration/entra/config`,
      control: () => screen.findByRole("button", { name: "Save & test" }), working: { name: "Saving..." } });
  });

  const sync = { [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                 [`GET ${M}/integration/gophish/campaigns`]: { body: GP_CAMPAIGNS } };
  const syncPanel = <main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>;
  test("GoPhish sync's Test", async () => {
    await pressHeld({ view: syncPanel, request: `GET ${M}/integration/gophish/status`, first: { body: GOPHISH },
      before: () => screen.findByText(/^connected to/),
      control: () => screen.getByRole("button", { name: "Test" }), working: { name: "Testing..." } });
  });
  test("GoPhish sync's Campaigns", async () => {
    await pressHeld({ routes: { [`GET ${M}/integration/gophish/status`]: { body: GOPHISH } }, view: syncPanel,
      request: `GET ${M}/integration/gophish/campaigns`,
      control: () => screen.findByRole("button", { name: "Campaigns" }), working: { name: "Loading..." } });
  });
  test("GoPhish sync's Sync now", async () => {
    await pressHeld({ routes: sync, view: syncPanel, request: `POST ${M}/integration/gophish/sync`,
      control: () => screen.findByRole("button", { name: "Sync now" }), working: { name: "Syncing..." } });
  });
  test("GoPhish sync's Save & connect", async () => {
    await pressHeld({ routes: sync, view: syncPanel, request: `POST ${M}/integration/gophish/config`,
      control: () => screen.findByRole("button", { name: "Save & connect" }), working: { name: "Saving..." } });
  });
  test("a GoPhish campaign's Complete", async () => {
    sure();
    await pressHeld({ routes: sync, view: syncPanel, request: `POST ${M}/integration/gophish/campaigns/17/complete`,
      before: async (user) => {
        await user.click(await screen.findByRole("button", { name: "Campaigns" }));
        await screen.findByRole("button", { name: "Complete" });
      },
      control: () => screen.getByRole("button", { name: "Complete" }), working: { name: "Completing..." } });
  });
  test("a GoPhish campaign's Delete", async () => {
    sure();
    await pressHeld({ routes: sync, view: syncPanel, request: `DELETE ${M}/integration/gophish/campaigns/17`,
      before: async (user) => {
        await user.click(await screen.findByRole("button", { name: "Campaigns" }));
        await screen.findByRole("button", { name: "Delete" });
      },
      control: () => screen.getByRole("button", { name: "Delete" }), working: { name: "Deleting..." } });
  });

  const control = <main><GoPhishControlPanel tenantId="t1" role="org_admin" /></main>;
  const CONTENT = { [`GET ${M}/integration/gophish/templates`]: { body: [{ id: 1, name: "Invoice" }] },
    [`GET ${M}/integration/gophish/pages`]: { body: [{ id: 2, name: "Login page", capture_passwords: false }] },
    [`GET ${M}/integration/gophish/smtp`]: { body: [{ id: 3, name: "Mailer" }] },
    [`GET ${M}/integration/gophish/groups`]: { body: [{ id: 4, name: "All Staff", targets: 4 }] } };
  test("the campaign control's Load content", async () => {
    await pressHeld({ routes: CONTENT, view: control, request: `GET ${M}/integration/gophish/templates`,
      control: () => screen.getByRole("button", { name: "Load content" }), working: { name: "Loading..." } });
  });
  test("the campaign control's Push group", async () => {
    await pressHeld({ routes: CONTENT, view: control, request: `POST ${M}/integration/gophish/groups/from-roster`,
      control: () => screen.getByRole("button", { name: "Push group" }), working: { name: "Pushing..." } });
  });
  test("the campaign control's Launch campaign", async () => {
    await pressHeld({ routes: CONTENT, view: control, request: `POST ${M}/integration/gophish/campaigns/launch`,
      before: async (user) => {
        await user.click(screen.getByRole("button", { name: "Load content" }));
        await screen.findByRole("option", { name: "Invoice" });
        await user.type(screen.getByRole("textbox", { name: "Campaign name" }), "Q1 test");
        for (const [name, option] of [["Email template", "Invoice"], ["Landing page", "Login page"],
                                      ["Sending profile", "Mailer"], ["Target group", "All Staff (4)"]]) {
          await user.selectOptions(screen.getByRole("combobox", { name }), option);
        }
        await user.type(screen.getByRole("textbox", { name: "Phishing URL" }), "http://sim.example.test/x");
        await user.click(screen.getByRole("checkbox", { name: /^I confirm this phishing simulation/ }));
      },
      control: () => screen.getByRole("button", { name: "Launch campaign" }), working: { name: "Launching..." } });
  });

  const integration = { [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER };
  // the row's button opens a dialog that asks for a code (the gate of 23 December 2026): the dialog's own waits, and the
  // other secrets with it - the page behind it is inert
  const dialogOf = (label, word) => async (user) => {
    await user.click(within((await screen.findByText(label)).closest(".int-row"))
      .getByRole("button", { name: `${word} ${label}` }));                          // named for its secret (N1823)
    await typeOwnCode(user);
  };
  test("a secret's Rotate - and the other secrets wait with it", async () => {
    await pressHeld({ routes: integration, view: <main><Integration tenantId="t1" role="org_admin" /></main>,
      request: `POST ${M}/integration/rotate`, before: dialogOf("Webhook signing secret", "Rotate"),
      control: () => within(screen.getByRole("dialog")).getByRole("button", { name: "Rotate" }),
      working: { name: "Rotating..." } });
    busy(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(screen.getByText("Beacon ingest token").closest("[inert]")).not.toBeNull();
  });
  test("a secret's Generate", async () => {
    await pressHeld({ routes: integration, view: <main><Integration tenantId="t1" role="org_admin" /></main>,
      request: `POST ${M}/integration/rotate`, before: dialogOf("Beacon ingest token", "Generate"),
      control: () => within(screen.getByRole("dialog")).getByRole("button", { name: "Generate" }),
      working: { name: "Generating..." } });
  });
});

// jsdom has no layout: the rule is read (test/css.js)
test("a busy control looks busy - a button, and a Status select while its change is saved", () => {
  for (const sel of ['button[aria-disabled="true"]', 'select[aria-disabled="true"]']) {
    expect(declsOf(outside(), sel), sel).toMatch(/opacity:\s*0\.6;[^}]*cursor:\s*progress/);
  }
});

describe("a Status change on its way: the select keeps the focus and shows the status being saved", () => {
  test("a change made meanwhile is refused; once saved, the saved status shows and the select is free", async () => {
    const held = deferred();
    const server = fakeServer({ [`GET ${M}/campaigns`]: [{ body: CAMPAIGNS },
                                                         { body: [{ ...CAMPAIGNS[0], status: "completed" }, CAMPAIGNS[1]] }],
                                [`PATCH ${M}/campaigns/c1`]: () => held.promise });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const user = userEvent.setup();
    const select = await screen.findByRole("combobox", { name: "Status of Invoice lure" });
    await user.selectOptions(select, "completed");
    expect(server.sent(`PATCH ${M}/campaigns/c1`).map((r) => r.json())).toEqual([{ status: "completed" }]);
    busy(select);
    expect(select).toHaveFocus();
    expect(select).toHaveValue("completed");
    busy(screen.getByRole("combobox", { name: "Status of Parcel notice" }));
    await user.selectOptions(select, "halted");                       // arrowed on while the first is saved
    expect(server.sent(`PATCH ${M}/campaigns/c1`)).toHaveLength(1);
    expect(select).toHaveValue("completed");
    held.resolve({ body: { ...CAMPAIGNS[0], status: "completed" } });
    await waitFor(() => expect(select).not.toHaveAttribute("aria-disabled"));
    expect(select).toHaveValue("completed");
  });

  test("a refused change: the saved status shows again and the error is said", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: CAMPAIGNS }, [`PATCH ${M}/campaigns/c1`]: REFUSED });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const user = userEvent.setup();
    const select = await screen.findByRole("combobox", { name: "Status of Invoice lure" });
    const alerts = screen.getAllByRole("alert");
    await user.selectOptions(select, "halted");
    await waitFor(() => expect(alerts.map((a) => a.textContent)).toContain(REFUSED.body.detail));
    expect(select).toHaveValue("running");
    expect(select).not.toHaveAttribute("aria-disabled");
  });
});

// a region present before the action says it after
const saidBy = (regions, text) => waitFor(() => expect(regions.map((r) => r.textContent.replace(/\s+/g, " ").trim()),
  `said by a region present from the start: ${text}`).toContain(text));

describe("what Manage and Integration answer is heard: regions present from the start", () => {
  test("Campaigns: a deleted campaign, a created one, a refusal", async () => {
    sure();
    const server = fakeServer({ [`GET ${M}/campaigns`]: { body: CAMPAIGNS }, [`DELETE ${M}/campaigns/c1`]: REFUSED });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const user = userEvent.setup();
    await screen.findByText("Invoice lure");
    const [statuses, alerts] = [screen.getAllByRole("status"), screen.getAllByRole("alert")];
    await user.click(within(rowOf("Invoice lure")).getByRole("button", { name: "Delete" }));
    await saidBy(alerts, REFUSED.body.detail);
    server.on(`DELETE ${M}/campaigns/c1`, { status: 204 });
    server.on(`GET ${M}/campaigns`, { body: [CAMPAIGNS[1]] });
    await user.click(within(rowOf("Invoice lure")).getByRole("button", { name: "Delete" }));
    await saidBy(statuses, 'Deleted "Invoice lure".');
    server.on(`POST ${M}/campaigns`, { body: CAMPAIGN("c3", "Q1 test") });
    await user.click(screen.getByRole("button", { name: "+ New campaign" }));
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Q1 test");
    await user.click(screen.getByRole("button", { name: "Create campaign" }));
    await saidBy(statuses, 'Campaign "Q1 test" created.');
  });

  test("Employees: a departure, a removal, a refusal", async () => {
    sure();
    const server = fakeServer({ [`GET ${M}/employees`]: { body: PEOPLE },
                                [`PATCH ${M}/employees/e1`]: { body: { ...PEOPLE[0], active: false } },
                                [`DELETE ${M}/employees/e2`]: REFUSED });
    render(<main><ManageRoster tenantId="t1" /></main>);
    const user = userEvent.setup();
    await screen.findByText("Ana Lima");
    const [statuses, alerts] = [screen.getAllByRole("status"), screen.getAllByRole("alert")];
    await user.click(screen.getByRole("button", { name: "Mark departed: Ana Lima" }));
    await saidBy(statuses, "Ana Lima marked as departed.");
    await user.click(within(rowOf("Bo Chen")).getByRole("button", { name: "Remove" }));
    await saidBy(alerts, REFUSED.body.detail);
    server.on(`DELETE ${M}/employees/e2`, { status: 204 });
    server.on(`GET ${M}/employees`, { body: [PEOPLE[0]] });
    await user.click(within(rowOf("Bo Chen")).getByRole("button", { name: "Remove" }));
    await saidBy(statuses, "Removed Bo Chen.");
  });

  test("Settings: a save, a recompute, a refusal", async () => {
    signIn({ role: "org_admin" });
    const server = fakeServer({ [`GET ${M}/settings`]: { body: SCORING },
      [`GET ${M}/sign-in-countries`]: { body: setting() }, [`PATCH ${M}/settings`]: REFUSED,
      "POST /api/v1/tenants/t1/recompute": { body: { status: "ok" } } });
    render(<main><ManageSettings tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /^Peak/ }));
    const scoring = panelOf("Scoring model");
    const [statuses, alerts] = [within(scoring).getAllByRole("status"), within(scoring).getAllByRole("alert")];
    await user.click(screen.getByRole("button", { name: "Save" }));
    await saidBy(alerts, REFUSED.body.detail);
    server.on(`PATCH ${M}/settings`, { body: { ...SCORING, aggregation: "peak" } });
    await user.click(screen.getByRole("button", { name: "Save" }));
    await saidBy(statuses, "Saved. Recompute to apply the change to stored scores.");
    await user.click(screen.getByRole("button", { name: "Recompute now" }));
    await saidBy(statuses, "Recompute complete - scores now reflect this model.");
  });

  test("the connection status: a refused refresh", async () => {
    fakeServer({ [`GET ${M}/integration/status`]: [{ body: STATUS }, REFUSED] });
    render(<main><StatusPanel tenantId="t1" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/events total/);
    const alerts = screen.getAllByRole("alert");
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    await saidBy(alerts, REFUSED.body.detail);
  });

  test("the directory: what a save found, a refusal", async () => {
    const server = fakeServer({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                                [`GET ${M}/integration/entra/preview`]: REFUSED,
                                [`POST ${M}/integration/entra/config`]: { body: { ok: true } } });
    render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^configured but not reachable/);
    const [statuses, alerts] = [screen.getAllByRole("status"), screen.getAllByRole("alert")];
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await saidBy(alerts, REFUSED.body.detail);
    server.on(`GET ${M}/integration/entra/status`, { body: { ...ENTRA, ok: true } });
    await user.click(screen.getByRole("button", { name: "Save & test" }));
    await saidBy(statuses, "Connected to Microsoft Graph.");
  });

  test("GoPhish sync: a test, a refusal", async () => {
    const server = fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                                [`POST ${M}/integration/gophish/sync`]: REFUSED });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^connected to/);
    const [statuses, alerts] = [screen.getAllByRole("status"), screen.getAllByRole("alert")];
    await user.click(screen.getByRole("button", { name: "Sync now" }));
    await saidBy(alerts, REFUSED.body.detail);
    expect(server.sent(`POST ${M}/integration/gophish/sync`)).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Test" }));
    await saidBy(statuses, "Reachable - 2 campaign(s).");
  });

  test("the campaign control: a pushed group, a refusal", async () => {
    const server = fakeServer({ [`POST ${M}/integration/gophish/groups/from-roster`]: REFUSED,
                                [`GET ${M}/integration/gophish/groups`]: { body: [] } });
    render(<main><GoPhishControlPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    const [statuses, alerts] = [screen.getAllByRole("status"), screen.getAllByRole("alert")];
    await user.click(screen.getByRole("button", { name: "Push group" }));
    await saidBy(alerts, REFUSED.body.detail);
    server.on(`POST ${M}/integration/gophish/groups/from-roster`, { body: { name: "All Staff", targets: 4 } });
    await user.click(screen.getByRole("button", { name: "Push group" }));
    await saidBy(statuses, 'Group "All Staff" pushed with 4 target(s).');
  });

  test("the secrets: a refused rotate", async () => {
    fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
      [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
      [`GET ${M}/service-tokens`]: NEVER, [`POST ${M}/integration/rotate`]: REFUSED });
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    const row = (await screen.findByText("Webhook signing secret")).closest(".int-row");
    await user.click(within(row).getByRole("button", { name: "Rotate Webhook signing secret" }));
    const alerts = within(screen.getByRole("dialog")).getAllByRole("alert");       // there before the code is sent
    await answerSecret(user, "Webhook signing secret");
    await saidBy(alerts, REFUSED.body.detail);
  });
});

// a region whose words do not change is not said again: each press empties the error first
describe("the same refusal twice is said twice: each press starts clean", () => {
  async function twice(press, alerts) {
    await press();
    await saidBy(alerts(), REFUSED.body.detail);
    await press();
    await waitFor(() => expect(alerts().map((a) => a.textContent)).not.toContain(REFUSED.body.detail));
  }

  test("a secret's Rotate", async () => {
    const held = deferred();
    fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
      [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
      [`GET ${M}/service-tokens`]: NEVER, [`POST ${M}/integration/rotate`]: [REFUSED, () => held.promise] });
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    const row = (await screen.findByText("Webhook signing secret")).closest(".int-row");
    await user.click(within(row).getByRole("button", { name: "Rotate Webhook signing secret" }));
    await twice(() => answerSecret(user, "Webhook signing secret"), () => screen.getAllByRole("alert"));
  });

  test("the connection status's Refresh", async () => {
    const held = deferred();
    fakeServer({ [`GET ${M}/integration/status`]: [{ body: STATUS }, REFUSED, () => held.promise] });
    render(<main><StatusPanel tenantId="t1" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/events total/);
    await twice(() => user.click(screen.getByRole("button", { name: /^Refresh/ })), () => screen.getAllByRole("alert"));
  });

  test("the scoring model's Recompute now", async () => {
    signIn({ role: "org_admin" });
    const held = deferred();
    fakeServer({ [`GET ${M}/settings`]: { body: SCORING }, [`GET ${M}/sign-in-countries`]: { body: setting() },
                 "POST /api/v1/tenants/t1/recompute": [REFUSED, () => held.promise] });
    render(<main><ManageSettings tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByRole("button", { name: "Recompute now" });
    await twice(() => user.click(screen.getByRole("button", { name: /^Recompute/ })),
                () => within(panelOf("Scoring model")).getAllByRole("alert"));
  });
});

describe("a control that goes with its row or its form sends the focus to what tells the outcome", () => {
  test("a deleted campaign: the line that says so", async () => {
    sure();
    fakeServer({ [`GET ${M}/campaigns`]: [{ body: CAMPAIGNS }, { body: [CAMPAIGNS[1]] }],
                 [`DELETE ${M}/campaigns/c1`]: { status: 204 } });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("Invoice lure")).closest("tr")).getByRole("button", { name: "Delete" }));
    const line = await screen.findByText('Deleted "Invoice lure".');
    await waitFor(() => expect(line.closest("[role='status']")).toHaveFocus());
  });

  test("a created campaign: its form closes, the focus is back on + New campaign", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: CAMPAIGNS }, [`POST ${M}/campaigns`]: { body: CAMPAIGN("c3", "Q1") } });
    render(<main><ManageCampaigns tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "+ New campaign" }));
    await user.type(screen.getByRole("textbox", { name: "Name" }), "Q1");
    await user.click(screen.getByRole("button", { name: "Create campaign" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "+ New campaign" })).toHaveFocus());
  });

  test("a removed employee: the line that says so", async () => {
    sure();
    fakeServer({ [`GET ${M}/employees`]: [{ body: PEOPLE }, { body: [PEOPLE[1]] }],
                 [`DELETE ${M}/employees/e1`]: { status: 204 } });
    render(<main><ManageRoster tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("Ana Lima")).closest("tr")).getByRole("button", { name: "Remove" }));
    const line = await screen.findByText("Removed Ana Lima.");
    await waitFor(() => expect(line.closest("[role='status']")).toHaveFocus());
  });

  test("an added employee and an import: the form closes, the focus is back on its button", async () => {
    fakeServer({ [`GET ${M}/employees`]: { body: PEOPLE }, [`POST ${M}/employees`]: { body: PERSON("e3", "Cy Diaz") },
                 [`POST ${M}/employees/import`]: { body: { created: 1, updated: 0, skipped: 0, errors: [] } } });
    render(<main><ManageRoster tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "+ Add employee" }));
    for (const [name, text] of [["Full name", "Cy Diaz"], ["Email", "cy@example.test"], ["Department", "Sales"],
                                ["Job title", "Clerk"]]) {
      await user.type(screen.getByRole("textbox", { name }), text);
    }
    await user.click(screen.getByRole("button", { name: "Add employee" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "+ Add employee" })).toHaveFocus());
    await user.click(screen.getByRole("button", { name: /Import CSV/ }));
    await user.upload(screen.getByLabelText("CSV file of employees"),
                      new File(["full_name,email\n"], "people.csv", { type: "text/csv" }));
    await user.click(screen.getByRole("button", { name: "Import" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Import CSV/ })).toHaveFocus());
  });

  test("a saved scoring model: Save has nothing to save now - the focus goes to the line that says it saved",
    async () => {
      signIn({ role: "org_admin" });
      fakeServer({ [`GET ${M}/settings`]: { body: SCORING }, [`GET ${M}/sign-in-countries`]: { body: setting() },
                   [`PATCH ${M}/settings`]: { body: { ...SCORING, aggregation: "peak" } } });
      render(<main><ManageSettings tenantId="t1" role="org_admin" /></main>);
      const user = userEvent.setup();
      await user.click(await screen.findByRole("radio", { name: /^Peak/ }));
      await user.click(screen.getByRole("button", { name: "Save" }));
      const line = await screen.findByText("Saved. Recompute to apply the change to stored scores.");
      await waitFor(() => expect(line.closest("[role='status']")).toHaveFocus());
      expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    });

  test("a deleted GoPhish campaign: the line that says so", async () => {
    sure();
    fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                 [`GET ${M}/integration/gophish/campaigns`]: [{ body: GP_CAMPAIGNS }, { body: [] }],
                 [`DELETE ${M}/integration/gophish/campaigns/17`]: { body: { status: "deleted" } } });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Campaigns" }));
    await user.click(await screen.findByRole("button", { name: "Delete" }));
    const line = await screen.findByText("Campaign #17 deleted.");
    await waitFor(() => expect(line.closest("[role='status']")).toHaveFocus());
  });
});
