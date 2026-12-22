// Phase 9c, F-a (N3536; K8-a-2's finding, N3410, for the console's other secrets): React writes a controlled input's
// value into its value ATTRIBUTE - so a password or a connection's secret typed into one stood in the page's HTML:
// DevTools' Elements, outerHTML, a saved copy of the page, a CSS attribute selector's reach. Each such field holds it
// in its value property alone (hooks.js useTypedSecret): never in an attribute, never in the serialised page - while
// it is typed, after a refusal (the field keeps what was typed, as before), and after a save (emptied, as before).
// Only fetch is replaced.
import { readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import AccountLink from "./components/AccountLink.jsx";
import Login from "./components/Login.jsx";
import DirectoryPanel from "./components/integration/DirectoryPanel.jsx";
import GoPhishSyncPanel from "./components/integration/GoPhishSyncPanel.jsx";
import { useTypedSecret } from "./hooks.js";
import { LOGIN, fakeServer } from "./test/server.js";

const I = "/api/v1/tenants/t1/manage/integration";
const SECRET = "violet-harbor-ceramic-47";
const REFUSED = { status: 409, body: { detail: "Refused in this test." } };
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const ENTRA = { source: "tenant", ok: false, configured: true, error: "", entra_tenant_id: "contoso.test",
  client_id_set: true, client_secret_set: true };
const LDAP = { source: "tenant", ok: false, configured: true, error: "", ldap_uri: "ldaps://dc.contoso.test",
  ldap_base_dn: "DC=contoso", ldap_bind_dn: "svc@contoso.test", ldap_user_filter: "", bind_password_set: true };
const STATUSES = { [`GET ${I}/gophish/status`]: { body: GOPHISH }, [`GET ${I}/entra/status`]: { body: ENTRA },
  [`GET ${I}/ldap/status`]: { body: LDAP } };
const LINK = { purpose: "invite", email: "new.person@example.test", organisation: "Northwind",
  expires_at: "2026-12-31T09:30:00Z" };
const INSPECT = "POST /api/v1/account/link/inspect";
const COMPLETE = "POST /api/v1/account/link/complete";
const press = (user, name) => user.click(screen.getByRole("button", { name }));

// each field: its panel or screen, how it is reached, its label, the save's button and request, what of the request
// holds it, and whether a save empties it (the sign-in's screens move on instead)
const FIELDS = [
  ["the GoPhish API key", { view: <GoPhishSyncPanel tenantId="t1" role="org_admin" />, label: /^API key/,
    ready: () => screen.findByText(/^connected to/), save: "Save & connect", request: `POST ${I}/gophish/config`,
    sent: "api_key", saved: { body: GOPHISH } }],
  ["the Entra client secret", { view: <DirectoryPanel tenantId="t1" role="org_admin" />, label: /^Client secret/,
    ready: () => screen.findByText(/^configured but/), save: "Save & test", request: `POST ${I}/entra/config`,
    sent: "client_secret", saved: { body: ENTRA } }],
  ["the LDAP bind password", { view: <DirectoryPanel tenantId="t1" role="org_admin" />, label: /^Bind password/,
    ready: async (user) => { await press(user, "On-prem AD (LDAP)"); await screen.findByText(/^configured but/); },
    save: "Save & test", request: `POST ${I}/ldap/config`, sent: "bind_password", saved: { body: LDAP } }],
  ["the sign-in's password", { view: <Login onStep={() => {}} initialEmail="op@example.test" />, label: "Password",
    ready: async () => {}, save: "Sign in", request: LOGIN, sent: "password" }],
  ["a link's new password", { view: <AccountLink token={"t".repeat(43)} onDone={() => {}} onCancel={() => {}} />,
    label: "New password", ready: () => screen.findByLabelText("New password"), also: "Repeat the password",
    save: "Set password", request: COMPLETE, sent: "password" }],
];

// nowhere in the page but in a field's value property
function nowhereInThePage() {
  expect(document.documentElement.outerHTML).not.toContain(SECRET);
  const held = [...document.querySelectorAll("*")].flatMap((el) => [...el.attributes])
    .filter((a) => a.value.includes(SECRET));
  expect(held).toEqual([]);
  expect(document.querySelector('input[value^="violet"]')).toBeNull();
}
const bodyOf = (request) => (typeof request.body === "string" && request.body.startsWith("{") ? request.json()
  : Object.fromEntries(request.form()));

async function typed({ view, label, ready, also, request }, answer) {
  const server = fakeServer({ ...STATUSES, [INSPECT]: { body: LINK }, [request]: answer });
  render(<main>{view}</main>);
  const user = userEvent.setup();
  await ready(user);
  const field = screen.getByLabelText(label);
  await user.type(field, SECRET);
  if (also) await user.type(screen.getByLabelText(also), SECRET);
  return { server, user, field };
}

describe("a secret typed is in its field's value alone (N3536)", () => {
  test.each(FIELDS)("%s: while typed, and after a refusal - the field keeps it, the page's HTML never holds it",
    async (_, it) => {
      const { server, user, field } = await typed(it, REFUSED);
      expect(field).toHaveValue(SECRET);
      nowhereInThePage();
      await press(user, it.save);
      expect(await screen.findByText("Refused in this test.")).toBeInTheDocument();
      expect(bodyOf(server.sent(it.request)[0])[it.sent]).toBe(SECRET);
      expect(screen.getByLabelText(it.label)).toHaveValue(SECRET);        // typed again only where it was wrong
      nowhereInThePage();
    });

  test.each(FIELDS.filter(([, it]) => it.saved))("%s: a save sends it and empties the field; the next sends none",
    async (_, it) => {
      const { server, user, field } = await typed(it, it.saved);
      await press(user, it.save);
      await waitFor(() => expect(field).toHaveValue(""));
      nowhereInThePage();
      await waitFor(() => expect(screen.getByRole("button", { name: it.save })).not.toHaveAttribute("aria-disabled"));
      await press(user, it.save);
      await waitFor(() => expect(server.sent(it.request)).toHaveLength(2));
      expect(server.sent(it.request).map((r) => r.json()[it.sent])).toEqual([SECRET, undefined]);
    });

  // read from the field itself at the save: what a password manager puts there without an event React hears is sent
  test("the GoPhish key as the field holds it is what is saved", async () => {
    const { server, user, field } = await typed(FIELDS[0][1], { body: GOPHISH });
    field.value = "put-there-by-a-manager";
    await press(user, "Save & connect");
    await waitFor(() => expect(server.sent(`POST ${I}/gophish/config`)).toHaveLength(1));
    expect(server.sent(`POST ${I}/gophish/config`)[0].json().api_key).toBe("put-there-by-a-manager");
  });

  test("the directory's two forms each keep what was typed while the other is shown", async () => {
    const { server, user } = await typed(FIELDS[1][1], { body: ENTRA });
    await press(user, "On-prem AD (LDAP)");
    expect(await screen.findByLabelText(/^Bind password/)).toHaveValue("");
    nowhereInThePage();
    await user.type(screen.getByLabelText(/^Bind password/), "a-bind-password");
    await press(user, "Azure AD (Entra)");
    expect(await screen.findByLabelText(/^Client secret/)).toHaveValue(SECRET);
    nowhereInThePage();
    await press(user, "Save & test");
    await waitFor(() => expect(server.sent(`POST ${I}/entra/config`)).toHaveLength(1));
    expect(server.sent(`POST ${I}/entra/config`)[0].json()).toEqual({ tenant_id: "contoso.test",
      client_secret: SECRET });
    await waitFor(() => expect(screen.getByLabelText(/^Client secret/)).toHaveValue(""));
    await press(user, "On-prem AD (LDAP)");                        // the save emptied its own form's field alone
    expect(await screen.findByLabelText(/^Bind password/)).toHaveValue("a-bind-password");
  });

  test("one emptied while its field is not shown stays empty when it is shown again", async () => {
    let secret;
    function Form({ shown }) {
      secret = useTypedSecret();
      return shown && <input aria-label="It" type="password" ref={secret.ref} />;
    }
    const { rerender } = render(<Form shown />);
    await userEvent.setup().type(screen.getByLabelText("It"), SECRET);
    expect(secret.read()).toBe(SECRET);
    rerender(<Form shown={false} />);
    expect(secret.read()).toBe(SECRET);                                 // kept in memory, as a state would keep it
    secret.empty();
    expect(secret.read()).toBe("");
    rerender(<Form shown />);
    expect(screen.getByLabelText("It")).toHaveValue("");
  });

  test("the sign-in's button waits for a password, and again once it is taken out", async () => {
    const { user, field } = await typed(FIELDS[3][1], REFUSED);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    await user.clear(field);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
  });

  test("a link's button waits for both passwords", async () => {
    fakeServer({ [INSPECT]: { body: LINK } });
    render(<main>{FIELDS[4][1].view}</main>);
    const user = userEvent.setup();
    const first = await screen.findByLabelText("New password");
    const button = screen.getByRole("button", { name: "Set password" });
    expect(button).toBeDisabled();
    await user.type(first, SECRET);
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText("Repeat the password"), SECRET);
    expect(button).toBeEnabled();
    await user.clear(first);
    expect(button).toBeDisabled();
  });

  test("two passwords that differ are refused here, and nothing is sent", async () => {
    const { server, user } = await typed(FIELDS[4][1], REFUSED);
    fireEvent.change(screen.getByLabelText("Repeat the password"), { target: { value: `${SECRET}x` } });
    await press(user, "Set password");
    expect(await screen.findByText("The two passwords are not the same.")).toBeInTheDocument();
    expect(server.sent(COMPLETE)).toHaveLength(0);
    nowhereInThePage();
  });

  // a password manager neither offers this site's own saved password for a connection's secret nor saves one (as the
  // Claude key's field, SR-11)
  test.each(FIELDS.filter(([, it]) => it.saved))("%s is no sign-in's password to a password manager", async (_, it) => {
    const { field } = await typed(it, it.saved);
    expect(field).toHaveAttribute("autocomplete", "new-password");
    expect(field).toHaveAttribute("type", "password");
  });
});

// The rule for every field to come: no password field of the console or the portal's page is drawn with its value
describe("no password field is drawn with a value (N3536)", () => {
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory()
    ? walk(join(dir, e.name)) : [join(dir, e.name)]));
  const tagsOf = (text) => text.split(/<input\b/).slice(1).map((rest) => {
    let depth = 0;                                                  // to the tag's end: a ">" outside its braces
    const end = [...rest].findIndex((ch) => {
      if (ch === "{") depth += 1;
      if (ch === "}") depth -= 1;
      return ch === ">" && depth === 0;
    });
    return rest.slice(0, end);
  }).filter((tag) => /type="password"/.test(tag));

  test("in the console", () => {
    const tags = walk(resolve("src")).filter((f) => /\.jsx$/.test(f) && !/\.test\.jsx$/.test(f))
      .flatMap((f) => tagsOf(readFileSync(f, "utf-8")));
    expect(tags).toHaveLength(7);       // the Claude key, GoPhish's, the directory's two, the sign-in's, a link's two
    expect(tags.filter((tag) => /\s(value|defaultValue)=/.test(tag))).toEqual([]);
  });

  test("in the portal's page", () => {
    const dir = resolve("..", "portal", "app", "static", "js");
    const tags = readdirSync(dir).filter((f) => f.endsWith(".js"))
      .flatMap((f) => tagsOf(readFileSync(join(dir, f), "utf-8")));
    expect(tags).toHaveLength(6);       // two sign-ins', a link's two, the webhook's header value, the service token
    expect(tags.filter((tag) => /\svalue=/.test(tag))).toEqual([]);
  });
});
