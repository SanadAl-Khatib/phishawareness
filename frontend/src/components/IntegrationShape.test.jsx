// Phase 8, O4b (the React review, lead 6: still drawn unchecked after O4): the super administrator's organisations,
// the Integration tab's reads and the scoring model are checked for what each draws (K2's rule, as O4's lists): an
// answer of another shape is a failed read - said in the panel's own error line - never a page the console cannot
// draw; every answer the backend gives passes (backend schemas.py OrganisationOut, IntegrationConfigOut,
// SecretRotateResult, IntegrationStatusOut / SourceHealth, GoPhishStatusOut, GoPhishCampaignView, ScoringSettingsOut;
// the plain answers of manage/directory.py and integrations/entra.py, ldap_dir.py, gophish_admin.py). Only fetch and
// the browser's own "are you sure?" are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { answerSecret } from "../test/ownCode.js";
import { fakeServer, signIn } from "../test/server.js";
import { setting } from "../test/signInCountries.jsx";
import Integration from "./Integration.jsx";
import ManageSettings from "./ManageSettings.jsx";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";
import StatusPanel from "./integration/StatusPanel.jsx";

const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
// ... and a CHANGE's answer of another shape: made all the same - said as made, never "try again" (C-4, N1131)
const ROTATED_UNREAD = "A new value was made, but the server's answer could not be read, so it cannot be shown - "
  + "the old value no longer works. Rotate again to get one you can copy.";
const SAVED_UNREAD = (what) => `Saved, but the server's answer could not be read - reload the page to see ${what}.`;
const saidInStatus = (text) => waitFor(() => expect(screen.getAllByRole("status").map((a) => a.textContent))
  .toContain(text));
const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ORG = { id: "o1", name: "Contoso", created_at: "2026-11-01T09:00:00Z", users: 2, invited: 1, employees: 30 };
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null };
const SOURCE = { source: "gophish", total_events: 12, events_24h: 3, last_event_at: "2026-11-29T08:00:00Z",
  event_types: { email_opened: 8, clicked_link: 4 } };
const STATUS = { tenant_id: "t1", webhook_secret_set: true, ingest_token_set: false, linked_campaigns: 1,
  total_campaigns: 2, sources: [SOURCE, { source: "beacon", total_events: 0, events_24h: 0, last_event_at: null,
  event_types: {} }], other_events: 0, last_event_at: null };
const ENTRA = { configured: true, tenant_id: "contoso.onmicrosoft.com", source: "tenant", ok: false,
  error: "the directory did not answer", entra_tenant_id: "contoso.onmicrosoft.com", client_id_set: true,
  client_secret_set: true };
const LDAP = { configured: true, uri: "ldaps://dc.corp.local", source: "tenant", ok: true, sample_count: 1,
  ldap_uri: "ldaps://dc.corp.local", ldap_base_dn: "DC=corp,DC=local", ldap_bind_dn: "svc@corp.local",
  ldap_user_filter: null, bind_password_set: true };
const PREVIEW = { users: [{ email: "ana@example.test", full_name: "Ana Lima", department: "Finance",
  job_title: "Clerk", office_location: null, seniority_level: "Staff", directory_id: "d1", enabled: true }] };
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const GP_CAMPAIGN = { id: 17, name: "Invoice lure", status: "In progress", launch_date: null,
  stats: { sent: 10, opened: 3, clicked: 1, submitted: 0, reported: 0 }, linked: true };
const SCORING = { tenant_id: "t1", aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant",
  alpha_source: "tenant", default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] };
const without = (o, key) => Object.fromEntries(Object.entries(o).filter(([k]) => k !== key));
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");
// the panel's own error line - its alert region (RA15) - says it
const saidInAlert = (text) => waitFor(() => expect(screen.getAllByRole("alert").map((a) => a.textContent)).toContain(text));

describe("the super administrator's organisations", () => {
  const open = (body) => {
    signIn({ email: "owner@example.test", role: "super_admin", tenant_id: null });
    fakeServer({ "GET /api/v1/organisations": [{ body }, { body: [ORG] }] });
    render(<App />);
    return userEvent.setup();
  };

  test("an answer of its shape is drawn - in the view and in the top bar's picker", async () => {
    open([ORG, { ...ORG, id: "o2", name: "Fabrikam", created_at: null, users: 0, invited: 0, employees: 0 }]);
    expect(await screen.findByRole("rowheader", { name: "Fabrikam" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Contoso" })).toBeInTheDocument();
  });

  test.each([
    ["not a list", { organisations: [ORG] }],
    ["a row null", [ORG, null]],
    ["a name an object", [{ ...ORG, name: { first: "Contoso" } }]],
    ["its id missing", [without(ORG, "id")]],
    ["its people a text", [{ ...ORG, employees: "30" }]],
    ["its date no time", [{ ...ORG, created_at: "soon" }]],
  ])("an answer of another shape is a failed read, with a way to try again: %s", async (_, body) => {
    const user = open(body);
    await saidInAlert(NOT_PROPER);
    expect(screen.getByRole("option", { name: "Could not load" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("rowheader", { name: "Contoso" })).toBeInTheDocument();
  });
});

describe("the Integration tab's configuration", () => {
  const open = (routes) => {
    fakeServer({ [`GET ${M}/integration/status`]: NEVER, [`GET ${M}/integration/entra/status`]: NEVER,
                 [`GET ${M}/integration/gophish/status`]: NEVER, [`GET ${M}/service-tokens`]: NEVER, ...routes });
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    return userEvent.setup();
  };

  test("an answer of its shape is drawn", async () => {
    open({ [`GET ${M}/integration`]: { body: INTEGRATION } });
    expect(await screen.findByText(INTEGRATION.webhook_url)).toBeInTheDocument();
  });

  test.each([
    ["not an object", [INTEGRATION]],
    ["the beacon's address a number", { ...INTEGRATION, beacon_url: 5 }],
    ["a secret's state a text", { ...INTEGRATION, webhook_secret_set: "yes" }],
    ["its organisation missing", without(INTEGRATION, "tenant_id")],
    ["the portal token's state a text", { ...INTEGRATION, portal_service_token_set: "no" }],
  ])("an answer of another shape is a failed read: %s", async (_, body) => {
    open({ [`GET ${M}/integration`]: { body } });
    expect(await screen.findByText(`Couldn't load integration config: ${NOT_PROPER}`)).toBeInTheDocument();
  });

  test("a rotation's answer: its value is shown - one of another shape is said as made: rotate again (C-4)",
    async () => {
    const server = { [`GET ${M}/integration`]: { body: INTEGRATION },
      [`POST ${M}/integration/rotate`]: [{ body: { tenant_id: "t1", field: "webhook_secret", value: { v: 1 } } },
                                         { body: { tenant_id: "t1", field: "webhook_secret", value: "s3cr3t-v4lue" } }] };
    const user = open(server);
    const row = (await screen.findByText("Webhook signing secret")).closest(".int-row");
    await user.click(within(row).getByRole("button", { name: "Rotate Webhook signing secret" }));   // N1823
    await answerSecret(user, "Webhook signing secret");
    await saidInAlert(ROTATED_UNREAD);
    await user.click(within(row).getByRole("button", { name: "Rotate Webhook signing secret" }));   // N1823
    await answerSecret(user, "Webhook signing secret");
    expect(await within(row).findByText("s3cr3t-v4lue")).toBeInTheDocument();
    });
});

describe("the connection status", () => {
  test("an answer of its shape is drawn", async () => {
    fakeServer({ [`GET ${M}/integration/status`]: { body: STATUS } });
    render(<main><StatusPanel tenantId="t1" /></main>);
    expect(await screen.findByText("events total - 3 in last 24h")).toBeInTheDocument();
  });

  test.each([
    ["its sources not a list", { ...STATUS, sources: SOURCE }],
    ["a source null", { ...STATUS, sources: [null] }],
    ["a source's count a text", { ...STATUS, sources: [{ ...SOURCE, total_events: "12" }] }],
    ["a source's kinds a list", { ...STATUS, sources: [{ ...SOURCE, event_types: [8, 4] }] }],
    ["a source's name a number", { ...STATUS, sources: [{ ...SOURCE, source: 1 }] }],
    ["a kind's count a text", { ...STATUS, sources: [{ ...SOURCE, event_types: { email_opened: "8" } }] }],
    ["a source's last event no time", { ...STATUS, sources: [{ ...SOURCE, last_event_at: "soon" }] }],
    ["its linked campaigns missing", without(STATUS, "linked_campaigns")],
    ["its other events a text", { ...STATUS, other_events: "0" }],
  ])("an answer of another shape is a failed read - said, and nothing says Checking... for ever: %s", async (_, body) => {
    fakeServer({ [`GET ${M}/integration/status`]: { body } });
    render(<main><StatusPanel tenantId="t1" /></main>);
    await saidInAlert(NOT_PROPER);
    expect(screen.queryByText("Checking...")).toBeNull();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  });
});

describe("the directory", () => {
  const open = (routes) => {
    vi.stubGlobal("confirm", () => true);
    fakeServer(routes);
    render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
    return userEvent.setup();
  };

  test("answers of their shape are drawn: Entra's state, its preview, LDAP's state", async () => {
    const user = open({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                        [`GET ${M}/integration/entra/preview`]: { body: PREVIEW },
                        [`GET ${M}/integration/ldap/status`]: { body: LDAP } });
    expect(await screen.findByText(/^configured but not reachable: the directory did not answer/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Preview" }));
    expect(await screen.findByText("Preview (first 1)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "On-prem AD (LDAP)" }));
    expect(await screen.findByText(/^bound - directory reachable/)).toBeInTheDocument();
  });

  test.each([
    ["Entra: its state's ok a text", { ...ENTRA, ok: "no" }],
    ["Entra: its error a number", { ...ENTRA, error: 502 }],
    ["Entra: its directory an object", { ...ENTRA, entra_tenant_id: { id: "contoso" } }],
    ["Entra: a secret's state a text", { ...ENTRA, client_secret_set: "yes" }],
    ["Entra: the app's state a text", { ...ENTRA, client_id_set: "yes" }],
    ["Entra: configured missing", without(ENTRA, "configured")],
  ])("an answer of another shape is a failed read: %s", async (_, body) => {
    open({ [`GET ${M}/integration/entra/status`]: { body } });
    await saidInAlert(NOT_PROPER);
  });

  test.each([
    ["LDAP: its server an object", { ...LDAP, ldap_uri: { host: "dc" } }],
    ["LDAP: the password's state a text", { ...LDAP, bind_password_set: "yes" }],
    ["LDAP: its source a number", { ...LDAP, source: 1 }],
    ["LDAP: its search base a number", { ...LDAP, ldap_base_dn: 1 }],
    ["LDAP: its account a number", { ...LDAP, ldap_bind_dn: 1 }],
    ["LDAP: its filter a number", { ...LDAP, ldap_user_filter: 1 }],
  ])("an answer of another shape is a failed read: %s", async (_, body) => {
    const user = open({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                        [`GET ${M}/integration/ldap/status`]: { body } });
    await screen.findByText(/^configured but not reachable/);
    await user.click(screen.getByRole("button", { name: "On-prem AD (LDAP)" }));
    await saidInAlert(NOT_PROPER);
  });

  test.each([
    ["its people not a list", { users: PREVIEW.users[0] }],
    ["a person null", { users: [null] }],
    ["a person's email a number", { users: [{ ...PREVIEW.users[0], email: 7 }] }],
    ["a person's seniority an object", { users: [{ ...PREVIEW.users[0], seniority_level: { level: 2 } }] }],
    ["a person's name a number", { users: [{ ...PREVIEW.users[0], full_name: 7 }] }],
    ["a person's department a number", { users: [{ ...PREVIEW.users[0], department: 7 }] }],
    ["a person's title a number", { users: [{ ...PREVIEW.users[0], job_title: 7 }] }],
    ["no answer at all", null],
  ])("a preview of another shape is a failed read: %s", async (_, body) => {
    const user = open({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                        [`GET ${M}/integration/entra/preview`]: { body } });
    await screen.findByText(/^configured but not reachable/);
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await saidInAlert(NOT_PROPER);
    expect(screen.queryByText(/^Preview \(first/)).toBeNull();
  });

  test("LDAP's preview of another shape is a failed read too", async () => {
    const user = open({ [`GET ${M}/integration/entra/status`]: { body: ENTRA },
                        [`GET ${M}/integration/ldap/status`]: { body: LDAP },
                        [`GET ${M}/integration/ldap/preview`]: { body: { users: [{ ...PREVIEW.users[0], email: 7 }] } } });
    await screen.findByText(/^configured but not reachable/);
    await user.click(screen.getByRole("button", { name: "On-prem AD (LDAP)" }));
    await screen.findByText(/^bound - directory reachable/);
    await user.click(screen.getByRole("button", { name: "Preview" }));
    await saidInAlert(NOT_PROPER);
  });
});

describe("GoPhish sync", () => {
  const open = (routes) => {
    fakeServer(routes);
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    return userEvent.setup();
  };

  test("answers of their shape are drawn: the connection, a save, the campaigns", async () => {
    const user = open({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                        [`POST ${M}/integration/gophish/config`]: { body: GOPHISH },
                        [`GET ${M}/integration/gophish/campaigns`]: { body: [GP_CAMPAIGN,
                          { id: 21, name: null, status: null, launch_date: null, stats: {}, linked: false }] } });
    expect(await screen.findByText(/^connected to https:\/\/127\.0\.0\.1:3333/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Save & connect" }));
    expect(await screen.findByText("Connected - 2 campaign(s) visible.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    expect(await screen.findByText("Invoice lure")).toBeInTheDocument();
  });

  test.each([
    ["reachable a text", { ...GOPHISH, reachable: "yes" }],
    ["its address a number", { ...GOPHISH, base_url: 3333 }],
    ["its campaigns' count a text", { ...GOPHISH, campaign_count: "2" }],
    ["the tenant's TLS choice a text", { ...GOPHISH, verify_tls_override: "true" }],
    ["its error an object", { ...GOPHISH, error: { message: "down" } }],
    ["configured a text", { ...GOPHISH, configured: "yes" }],
    ["its source a number", { ...GOPHISH, source: 1 }],
    ["the key's state a text", { ...GOPHISH, api_key_set: "yes" }],
    ["TLS verified a text", { ...GOPHISH, verify_tls: "yes" }],
  ])("a connection's answer of another shape is a failed read: %s", async (_, body) => {
    open({ [`GET ${M}/integration/gophish/status`]: { body } });
    await saidInAlert(NOT_PROPER);
  });

  test("a save's answer of another shape is said as made, never drawn - the connection shown stays (C-4)",
    async () => {
    const user = open({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                        [`POST ${M}/integration/gophish/config`]: { body: { ...GOPHISH, reachable: "yes" } } });
    await screen.findByText(/^connected to/);
    await user.click(screen.getByRole("button", { name: "Save & connect" }));
    await saidInStatus(SAVED_UNREAD("the connection"));
    expect(screen.getByText(/^connected to https:\/\/127\.0\.0\.1:3333/)).toBeInTheDocument();
    });

  test.each([
    ["not a list", { campaigns: [GP_CAMPAIGN] }],
    ["a campaign null", [null]],
    ["a name a number", [{ ...GP_CAMPAIGN, name: 17 }]],
    ["its numbers a list", [{ ...GP_CAMPAIGN, stats: [3, 1, 0] }]],
    ["an opened count a text", [{ ...GP_CAMPAIGN, stats: { opened: "3" } }]],
    ["linked a text", [{ ...GP_CAMPAIGN, linked: "yes" }]],
    ["an id a text", [{ ...GP_CAMPAIGN, id: "17" }]],
    ["a status a number", [{ ...GP_CAMPAIGN, status: 1 }]],
  ])("the campaigns' answer of another shape is a failed read: %s", async (_, body) => {
    const user = open({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                        [`GET ${M}/integration/gophish/campaigns`]: { body } });
    await screen.findByText(/^connected to/);
    await user.click(screen.getByRole("button", { name: "Campaigns" }));
    await saidInAlert(NOT_PROPER);
  });
});

describe("the campaign control's content from GoPhish", () => {
  const CONTENT = { templates: [{ id: 1, name: "Invoice" }],
    pages: [{ id: 2, name: "Login page", capture_credentials: true, capture_passwords: false }],
    smtp: [{ id: 3, name: "Mailer", from_address: "it@example.test" }], groups: [{ id: 4, name: "All Staff", targets: 4 }] };
  const open = (content) => {
    fakeServer(Object.fromEntries(Object.entries(content).map(([kind, body]) => [`GET ${M}/integration/gophish/${kind}`,
      { body }])));
    render(<main><GoPhishControlPanel tenantId="t1" role="org_admin" /></main>);
    return userEvent.setup();
  };

  test("answers of their shape are drawn", async () => {
    const user = open(CONTENT);
    await user.click(screen.getByRole("button", { name: "Load content" }));
    for (const name of ["Invoice", "Login page", "Mailer", "All Staff (4)"]) {
      expect(await screen.findByRole("option", { name })).toBeInTheDocument();
    }
  });

  test.each([
    ["the templates not a list", { templates: { id: 1 } }],
    ["a template's name an object", { templates: [{ id: 1, name: { text: "Invoice" } }] }],
    ["a page's password capture a text", { pages: [{ ...CONTENT.pages[0], capture_passwords: "no" }] }],
    ["a page's credential capture a text", { pages: [{ ...CONTENT.pages[0], capture_credentials: "yes" }] }],
    ["a sending profile's address a number", { smtp: [{ ...CONTENT.smtp[0], from_address: 7 }] }],
    ["a sending profile null", { smtp: [null] }],
    ["a group's targets a text", { groups: [{ id: 4, name: "All Staff", targets: "4" }] }],
    ["a group's id a text", { groups: [{ id: "4", name: "All Staff", targets: 4 }] }],
  ])("an answer of another shape is a failed read: %s", async (_, broken) => {
    const user = open({ ...CONTENT, ...broken });
    await user.click(screen.getByRole("button", { name: "Load content" }));
    await saidInAlert(NOT_PROPER);
    expect(screen.queryByRole("option", { name: "Mailer" })).toBeNull();
  });
});

describe("the scoring model", () => {
  // the model in use, as the panel's first line says it (the server default is written in the Override line too)
  const effective = () => within(screen.getByText("Currently scoring with").closest(".set-effective"));
  const open = (routes) => {
    signIn({ role: "org_admin" });
    fakeServer({ [`GET ${M}/sign-in-countries`]: { body: setting() }, ...routes });
    render(<main><ManageSettings tenantId="t1" role="org_admin" /></main>);
    return userEvent.setup();
  };

  test("answers of their shape are drawn: the model, and a save's", async () => {
    const user = open({ [`GET ${M}/settings`]: { body: SCORING },
                        [`PATCH ${M}/settings`]: { body: { ...SCORING, aggregation: "peak" } } });
    await screen.findByText("Currently scoring with");
    expect(effective().getByText("blend - alpha=0.5")).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: /^Peak/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await effective().findByText("peak")).toBeInTheDocument();
  });

  test.each([
    ["not an object", [SCORING]],
    ["its model a number", { ...SCORING, aggregation: 2 }],
    ["its weight a text", { ...SCORING, blend_alpha: "0.5" }],
    ["where it comes from missing", without(SCORING, "aggregation_source")],
    ["the server's weight null", { ...SCORING, default_blend_alpha: null }],
    ["the server's model a number", { ...SCORING, default_aggregation: 1 }],
  ])("an answer of another shape is a failed read: %s", async (_, body) => {
    open({ [`GET ${M}/settings`]: { body } });
    expect(await screen.findByText(`Couldn't load settings: ${NOT_PROPER}`)).toBeInTheDocument();
  });

  test("a save's answer of another shape is said as made, never drawn - the model shown stays (C-4)", async () => {
    const user = open({ [`GET ${M}/settings`]: { body: SCORING },
                        [`PATCH ${M}/settings`]: { body: { ...SCORING, aggregation: { name: "peak" } } } });
    await screen.findByText("Currently scoring with");
    await user.click(screen.getByRole("radio", { name: /^Peak/ }));
    await user.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(within(panelOf("Scoring model")).getAllByRole("status").map((a) => a.textContent))
      .toContain(SAVED_UNREAD("the model in use")));
    expect(effective().getByText("blend - alpha=0.5")).toBeInTheDocument();
  });
});
