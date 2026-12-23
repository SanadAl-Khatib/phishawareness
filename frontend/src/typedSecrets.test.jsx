// Phase 9c, F-a (N3536; K8-a-2's finding, N3410, for the console's other secrets): React writes a controlled input's
// value into its value ATTRIBUTE - so a password or a connection's secret typed into one stood in the page's HTML:
// DevTools' Elements, outerHTML, a saved copy of the page, a CSS attribute selector's reach. Each such field holds it
// in its value property alone (hooks.js useTypedSecret): never in an attribute, never in the serialised page - while
// it is typed, after a refusal (the field keeps what was typed, as before), and after a save (emptied, as before).
// F-c: a recovery code too - it works once, but one typed and never sent stays good (CodeStep, and CodeForm where it
// takes one) - and nowhere in React's own state either, where nothing on the page would show it (TS-1).
// Only fetch is replaced.
import { readFileSync, readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import AccountLink from "./components/AccountLink.jsx";
import CodeStep from "./components/CodeStep.jsx";
import Login from "./components/Login.jsx";
import DirectoryPanel from "./components/integration/DirectoryPanel.jsx";
import GoPhishSyncPanel from "./components/integration/GoPhishSyncPanel.jsx";
import { useTypedSecret } from "./hooks.js";
import TwoStepPanel from "./components/TwoStepPanel.jsx";
import { CODE, LOGIN, fakeServer, inMinutes } from "./test/server.js";

const I = "/api/v1/tenants/t1/manage/integration";
const SECRET = "violet-harbor-ceramic-47";
const REFUSED = { status: 409, body: { detail: "Refused in this test." } };
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const ENTRA = { source: "tenant", ok: false, configured: true, error: "", entra_tenant_id: "contoso.test",
  client_id_set: true, client_secret_set: true };
const LDAP = { source: "tenant", ok: false, configured: true, error: "", ldap_uri: "ldaps://dc.contoso.test",
  ldap_base_dn: "DC=contoso", ldap_bind_dn: "svc@contoso.test", ldap_user_filter: "", bind_password_set: true };
const STATUSES = { "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 8 } }, [`GET ${I}/gophish/status`]: { body: GOPHISH }, [`GET ${I}/entra/status`]: { body: ENTRA },
  [`GET ${I}/ldap/status`]: { body: LDAP } };
const LINK = { purpose: "invite", email: "new.person@example.test", organisation: "Northwind",
  expires_at: "2026-12-31T09:30:00Z" };
const INSPECT = "POST /api/v1/account/link/inspect";
const COMPLETE = "POST /api/v1/account/link/complete";
const REPLACE = "POST /api/v1/auth/two-step/replace/start";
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
  ["the sign-in's recovery code", { view: <CodeStep step={{ email: "op@example.test", expires_at: inMinutes(10) }}
    onSignedIn={() => {}} onStartAgain={() => {}} onCancel={() => {}} />, label: "Recovery code",
    ready: (user) => press(user, "Use a recovery code"), save: "Sign in", request: CODE, sent: "code" }],
  ["a recovery code for a new authenticator app", { view: <TwoStepPanel />, label: /or a recovery code$/,
    ready: async (user) => user.click(await screen.findByRole("button", { name: "Change authenticator app" })),
    save: "Continue", request: REPLACE, sent: "code" }],
];

// nowhere in the page but in a field's value property
function nowhereInThePage() {
  expect(document.documentElement.outerHTML).not.toContain(SECRET);
  const held = [...document.querySelectorAll("*")].flatMap((el) => [...el.attributes])
    .filter((a) => a.value.includes(SECRET));
  expect(held).toEqual([]);
  expect(document.querySelector('input[value^="violet"]')).toBeNull();
}
// ... and in nothing React keeps for the page: its fibers and their states, props and update queues (F-c, TS-1 - a state
// that held what was typed would draw the same page), the elements themselves left out
function nowhereInReact() {
  const seen = new Set(), found = [];
  const all = [document.querySelector("#root, body > div"), ...document.querySelectorAll("*")]
    .flatMap((el) => Object.keys(el).filter((key) => key.startsWith("__react")).map((key) => [el[key], key]));
  expect(all.length).toBeGreaterThan(1);
  while (all.length) {
    const [it, path] = all.pop();
    if (typeof it === "string") {
      if (it.includes(SECRET)) found.push(path);
    } else if (it && ["object", "function"].includes(typeof it) && !(it instanceof Node) && it !== window
               && !seen.has(it)) {
      seen.add(it);
      for (const key of Object.keys(it)) all.push([it[key], `${path.slice(-80)}.${key}`]);
    }
  }
  expect(found).toEqual([]);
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
      nowhereInReact();
      await press(user, it.save);
      expect(await screen.findByText("Refused in this test.")).toBeInTheDocument();
      expect(bodyOf(server.sent(it.request)[0])[it.sent]).toBe(SECRET);
      expect(screen.getByLabelText(it.label)).toHaveValue(SECRET);        // typed again only where it was wrong
      nowhereInThePage();
      nowhereInReact();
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

  // an app's code that was wrong is emptied for the next one, and so is the field when the other kind is chosen (as
  // before F-c): nothing is there to send, and the button says so
  const WRONG = { status: 403, body: { detail: "That code is not right.", code: "wrong_code" } };
  test("a code form's button is off again over the field it emptied", async () => {
    for (const it of [FIELDS[5][1], { ...FIELDS[6][1], label: /or a recovery code$/ }]) {
      const step = it.request === CODE;
      fakeServer({ ...STATUSES, [it.request]: WRONG });
      const { unmount } = render(<main>{it.view}</main>);
      const user = userEvent.setup();
      if (!step) await it.ready(user);
      const field = screen.getByLabelText(step ? "Code from your authenticator app" : it.label);
      const button = screen.getByRole("button", { name: it.save });
      expect(button).toBeDisabled();
      await user.type(field, "123456");
      expect(button).toBeEnabled();
      await user.click(button);
      expect(await screen.findByText("That code is not right.")).toBeInTheDocument();
      expect(field).toHaveValue("");
      expect(button).toBeDisabled();
      unmount();
    }
  });

  test("the other kind of code chosen: the field is empty and its button off", async () => {
    const { user, field } = await typed(FIELDS[5][1], REFUSED);
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    await press(user, "Use your authenticator app");
    expect(field).toHaveValue("");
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

  // A connection's secret says what the Claude key's field says (SR-11; F-c, TS-4). It is no password field any more
  // (the final security review, screens-5): Chromium takes a "new-password" field that a script empties after the save
  // for a changed password and offered to keep the key, in clear, at every save - and a password field with
  // autocomplete "off" once the view was left. A text field of dots is neither filled nor offered; "off" keeps what is
  // typed out of the browser's form history and out of what it restores after a restart, and no service reads it as
  // text to check or to go on with. The password managers that read an attribute of their own are asked as before.
  test.each(FIELDS.filter(([, it]) => it.saved))("%s is no sign-in's password to a password manager", async (_, it) => {
    const { field } = await typed(it, it.saved);
    const says = { type: "text", autocomplete: "off", spellcheck: "false", autocapitalize: "off",
                   writingsuggestions: "false", "data-secret": "", "data-1p-ignore": "", "data-lpignore": "true",
                   "data-bwignore": "" };
    expect(Object.fromEntries(Object.keys(says).map((name) => [name, field.getAttribute(name)]))).toEqual(says);
  });

  test("and it is drawn as dots, its hint in words", () => {
    const sheet = readFileSync(resolve("src", "styles.css"), "utf-8");
    expect(sheet).toMatch(/^input\[data-secret\] \{ -webkit-text-security: disc; \}$/m);
    expect(sheet).toMatch(/^input\[data-secret\]::placeholder \{ -webkit-text-security: none; \}$/m);
  });
});

// The rule for every field to come: no field of a password or a secret of the console or the portal's page is drawn with its value
describe("no field of a secret is drawn with a value (N3536)", () => {
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory()
    ? walk(join(dir, e.name)) : [join(dir, e.name)]));
  const tagsOf = (text, kind = /type="password"|\.\.\.STORED_SECRET|\$\{STORED_SECRET\}/) => text.split(/<input\b/).slice(1).map((rest) => {
    let depth = 0;                                                  // to the tag's end: a ">" outside its braces
    const end = [...rest].findIndex((ch) => {
      if (ch === "{") depth += 1;
      if (ch === "}") depth -= 1;
      return ch === ">" && depth === 0;
    });
    return rest.slice(0, end);
  }).filter((tag) => kind.test(tag));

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

  // ... nor a field that takes a recovery code (F-c): the console's two are read above, as they are drawn
  test("a recovery code's fields of the portal's page either", () => {
    const text = readFileSync(resolve("..", "portal", "app", "static", "js", "employee.js"), "utf-8");
    const tags = [...tagsOf(text, /autocapitalize="characters"/), ...tagsOf(text, /\$\{kind\}/)];
    expect(tags).toHaveLength(2);       // the sign-in's, and the form of a signed-in person's own changes
    expect(tags.filter((tag) => /\svalue=/.test(tag))).toEqual([]);
  });
});
