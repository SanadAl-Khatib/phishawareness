// Phase 8's fix round, C-4 with the manager's call N1131: three CHANGES have their answers checked (O4b) - a secret's
// rotation, the scoring model's save, the GoPhish connection's save. The server has made the change when its answer
// is read: an answer of another shape - or one that is no JSON at all (a proxy's page) - is said as made, with what
// the person must do to see it; never "try again" as for a read (tried again, a rotation makes a second secret, and
// the first one, never shown, has replaced the old one already). A save's caveat is said where its "Saved" is (the
// status line, as "Saved, but GoPhish isn't reachable."); a rotation that cannot be shown is a problem: its alert says
// to rotate again. The directory's two saves follow the same rule since F-c. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { answerSecret } from "../test/ownCode.js";
import { fakeServer, signIn } from "../test/server.js";
import { setting } from "../test/signInCountries.jsx";
import Integration from "./Integration.jsx";
import ManageSettings from "./ManageSettings.jsx";
import DirectoryPanel from "./integration/DirectoryPanel.jsx";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ROTATED = "A new value was made, but the server's answer could not be read, so it cannot be shown - the old "
  + "value no longer works. Rotate again to get one you can copy.";
const MODEL = "Saved, but the server's answer could not be read - reload the page to see the model in use.";
const CONNECTION = "Saved, but the server's answer could not be read - reload the page to see the connection.";
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null };
const SCORING = { tenant_id: "t1", aggregation: "blend", blend_alpha: 0.5, aggregation_source: "tenant",
  alpha_source: "tenant", default_aggregation: "blend", default_blend_alpha: 0.5, options: ["average", "peak", "blend"] };
const GOPHISH = { configured: true, base_url: "https://127.0.0.1:3333", reachable: true, campaign_count: 2,
  error: null, api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };
const said = (role) => screen.getAllByRole(role).map((r) => r.textContent).join(" | ");
// a 200 that is no JSON (a proxy's page in place of the API) for the change; the rest as the fake server answers
function pageFor(method, path) {
  const fake = globalThis.fetch;
  vi.stubGlobal("fetch", async (url, opts = {}) => (
    (opts.method || "GET").toUpperCase() === method && new URL(String(url), "http://console.test").pathname === path
      ? new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } })
      : fake(url, opts)));
}
const SHAPES = [["of another shape", "json"], ["that is no JSON", "page"]];

describe("a change whose answer cannot be read is said as made (C-4, N1131)", () => {
  test.each(SHAPES)("a rotation's answer %s: its alert says the old value is gone, and to rotate again", async (_, how) => {
    fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
      [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
      [`GET ${M}/service-tokens`]: NEVER,
      [`POST ${M}/integration/rotate`]: { body: { tenant_id: "t1", field: "webhook_secret", value: { v: 1 } } } });
    if (how === "page") pageFor("POST", `${M}/integration/rotate`);
    render(<main><Integration tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    const row = (await screen.findByText("Webhook signing secret")).closest(".int-row");
    await user.click(within(row).getByRole("button", { name: "Rotate Webhook signing secret" }));   // N1823
    await answerSecret(user, "Webhook signing secret");
    await waitFor(() => expect(said("alert")).toContain(ROTATED));
    expect(said("alert")).not.toMatch(/try again/i);
  });

  test.each(SHAPES)("the scoring model's save, its answer %s: \"Saved\" - reload to see the model in use",
    async (_, how) => {
      signIn({ role: "org_admin" });
      fakeServer({ [`GET ${M}/sign-in-countries`]: { body: setting() }, [`GET ${M}/settings`]: { body: SCORING },
                   [`PATCH ${M}/settings`]: { body: { ...SCORING, aggregation: { name: "peak" } } } });
      if (how === "page") pageFor("PATCH", `${M}/settings`);
      render(<main><ManageSettings tenantId="t1" role="org_admin" /></main>);
      const user = userEvent.setup();
      await screen.findByText("Currently scoring with");
      await user.click(screen.getByRole("radio", { name: /^Peak/ }));
      const save = screen.getByRole("button", { name: "Save" });
      await user.click(save);
      await waitFor(() => expect(said("status")).toContain(MODEL));
      expect(said("alert")).not.toMatch(/try again|did not answer/i);
      expect(save).toBeDisabled();                                          // nothing is left to save
      expect(screen.getAllByRole("status").find((line) => line.textContent.includes(MODEL))).toHaveFocus();
    });

  test.each(SHAPES)("the GoPhish connection's save, its answer %s: \"Saved\" - reload to see the connection",
    async (_, how) => {
      fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: GOPHISH },
                   [`POST ${M}/integration/gophish/config`]: { body: { ...GOPHISH, reachable: "yes" } } });
      if (how === "page") pageFor("POST", `${M}/integration/gophish/config`);
      render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
      const user = userEvent.setup();
      await screen.findByText(/^connected to/);
      const key = screen.getByLabelText(/API key/);
      await user.type(key, "a-new-key");
      await user.click(screen.getByRole("button", { name: "Save & connect" }));
      await waitFor(() => expect(said("status")).toContain(CONNECTION));
      expect(said("alert")).not.toMatch(/try again|did not answer/i);
      expect(key).toHaveValue("");                                          // saved: the key is not held on screen
    });

  // F-c, TS-2: the directory's two saves did not follow the rule - an answer that is no JSON was "try again", over a
  // secret that was saved and still held in its field. Nothing of what they answer is drawn (the status read after it
  // is), so only one that cannot be read at all is unread
  test.each([["Entra", "entra", /^Client secret/], ["LDAP", "ldap", /^Bind password/]])(
    "the %s connection's save, its answer that is no JSON: \"Saved\" - reload to see the connection",
    async (_, source, label) => {
      const status = { ok: false, configured: true, error: "", source: "tenant" };
      const server = fakeServer({ [`GET ${M}/integration/entra/status`]: { body: status },
        [`GET ${M}/integration/ldap/status`]: { body: status },
        [`POST ${M}/integration/${source}/config`]: { body: status } });
      pageFor("POST", `${M}/integration/${source}/config`);
      render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
      const user = userEvent.setup();
      await screen.findByText(/^configured but/);
      if (source === "ldap") {
        await user.click(screen.getByRole("button", { name: "On-prem AD (LDAP)" }));
        await screen.findByText(/^configured but/);
      } else await user.type(screen.getByLabelText(/^Application/), "an-app-id");
      const secret = screen.getByLabelText(label);
      await user.type(secret, "a-new-secret");
      const reads = server.sent(`GET ${M}/integration/${source}/status`).length;
      await user.click(screen.getByRole("button", { name: "Save & test" }));
      await waitFor(() => expect(said("status")).toContain(CONNECTION));
      expect(said("alert")).not.toMatch(/try again|did not answer/i);
      expect(secret).toHaveValue("");                                       // saved: not held on screen
      if (source === "entra") expect(screen.getByLabelText(/^Application/)).toHaveValue("");   // as after any save
      expect(server.sent(`GET ${M}/integration/${source}/status`)).toHaveLength(reads);
    });

  test("a directory's save that is refused is said as refused, its secret still in the field", async () => {
    fakeServer({ [`GET ${M}/integration/entra/status`]: { body: { ok: false, configured: true, error: "",
      source: "tenant" } }, [`POST ${M}/integration/entra/config`]: { status: 409, body: { detail: "Refused." } } });
    render(<main><DirectoryPanel tenantId="t1" role="org_admin" /></main>);
    const user = userEvent.setup();
    await screen.findByText(/^configured but/);
    await user.type(screen.getByLabelText(/^Client secret/), "a-new-secret");
    await user.click(screen.getByRole("button", { name: "Save & test" }));
    await waitFor(() => expect(said("alert")).toContain("Refused."));
    expect(said("status")).not.toContain("Saved");
    expect(screen.getByLabelText(/^Client secret/)).toHaveValue("a-new-secret");
  });

  test("a read keeps its words: its answer of another shape is a failed read - try again", async () => {
    fakeServer({ [`GET ${M}/integration/gophish/status`]: { body: { ...GOPHISH, reachable: "yes" } } });
    render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
    await waitFor(() => expect(said("alert"))
      .toContain("The server did not answer properly (200) - try again in a moment."));
  });
});
