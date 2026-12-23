// Phase 8, the React re-review's R-4: a rotation whose answer cannot be read (C-4, N1131) has made a new value on the
// server - the one shown before no longer works. Its alert said so, while that old value stayed on screen under it,
// with Copy and "copy now; not shown again", and in the landing-page snippet; after a first "Generate" the row kept
// "not set". Now an unread rotation takes the value shown before away - from its row and from the snippet - and the
// page reads the server again: the row says what the server holds ("configured", Rotate). A rotation refused (nothing
// made) keeps what is shown. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { answerSecret } from "../test/ownCode.js";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ROTATE = `POST ${M}/integration/rotate`;
const READ = `GET ${M}/integration`;
const ROTATED = "A new value was made, but the server's answer could not be read, so it cannot be shown - the old "
  + "value no longer works. Rotate again to get one you can copy.";
// a FIRST Generate's own words - no old value was there (I1; FirstGenerateUnread.test.jsx)
const FIRST = "A value was made, but the server's answer could not be read, so it cannot be shown. Rotate it to get "
  + "one you can copy.";
const INTEGRATION = (ingest) => ({ tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: ingest,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null });
const PAGE = () => new Response("<html><body>Proxy</body></html>", { status: 200,
                                                                     headers: { "Content-Type": "text/html" } });
const VALUE = (value) => ({ body: { tenant_id: "t1", field: "ingest_token", value } });
const said = () => screen.getAllByRole("alert").map((r) => r.textContent).join(" | ");
const row = () => screen.getByText("Beacon ingest token").closest(".int-row");
const snippet = () => screen.getByText("Landing-page snippet").closest(".int-snippet").querySelector("pre");

// the rotation's answers in turn: an answer the fake server gives, or PAGE - a 200 that is no JSON (a proxy's page)
function integration(reads, rotations) {
  const server = fakeServer({ [READ]: reads, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [ROTATE]: rotations.map((r) => (r === PAGE ? { body: {} } : r)) });
  const fake = globalThis.fetch;
  let n = 0;
  vi.stubGlobal("fetch", async (url, opts = {}) => {
    const rotating = (opts.method || "GET").toUpperCase() === "POST"
      && new URL(String(url), "http://console.test").pathname === `${M}/integration/rotate`;
    if (rotating && rotations[Math.min(n++, rotations.length - 1)] === PAGE) {
      await fake(url, opts);                                    // the server made the change; the page came back
      return PAGE();
    }
    return fake(url, opts);
  });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return { server, user: userEvent.setup() };
}

describe("an unread rotation takes the value shown before away (R-4)", () => {
  test("a value shown, then rotated again with an answer that cannot be read: gone from its row and the snippet",
    async () => {
      const { server, user } = integration([{ body: INTEGRATION(false) }, { body: INTEGRATION(true) }],
                                           [VALUE("tok-first-1"), PAGE]);
      await user.click(within(await screen.findByText("Beacon ingest token").then((t) => t.closest(".int-row")))
        .getByRole("button", { name: "Generate Beacon ingest token" }));
      await answerSecret(user, "Beacon ingest token");
      await waitFor(() => expect(within(row()).getByText("tok-first-1")).toBeInTheDocument());
      expect(snippet()).toHaveTextContent('token: "tok-first-1"');
      await user.click(within(row()).getByRole("button", { name: "Rotate Beacon ingest token" }));
      await answerSecret(user, "Beacon ingest token");
      await waitFor(() => expect(said()).toContain(ROTATED));
      expect(within(row()).queryByText("tok-first-1")).toBeNull();
      expect(within(row()).queryByText(/copy now/)).toBeNull();
      expect(snippet()).not.toHaveTextContent("tok-first-1");
      expect(snippet()).toHaveTextContent('token: "<YOUR_BEACON_INGEST_TOKEN>"');
      // ... and nothing asks for the value saved before: it no longer works
      expect(screen.queryByText(/paste the value you saved/)).toBeNull();
      await waitFor(() => expect(server.sent(READ)).toHaveLength(3));       // read again after each rotation
    });

  test("a first Generate whose answer cannot be read: the row follows the server - configured, Rotate", async () => {
    const { user } = integration([{ body: INTEGRATION(false) }, { body: INTEGRATION(true) }], [PAGE]);
    await user.click(within(await screen.findByText("Beacon ingest token").then((t) => t.closest(".int-row")))
      .getByRole("button", { name: "Generate Beacon ingest token" }));
    await answerSecret(user, "Beacon ingest token");
    await waitFor(() => expect(said()).toContain(FIRST));                     // changed on purpose (I1): no old value
    await waitFor(() => expect(row().querySelector(".int-status")).toHaveTextContent(/^. configured$/));
    expect(within(row()).getByRole("button", { name: "Rotate Beacon ingest token" })).toBeInTheDocument();
  });

  test("a rotation refused - nothing made: the value shown before stays", async () => {
    const { user } = integration([{ body: INTEGRATION(false) }, { body: INTEGRATION(true) }],
                                 [VALUE("tok-first-1"), { status: 503, body: { detail: "The server is busy." } }]);
    await user.click(within(await screen.findByText("Beacon ingest token").then((t) => t.closest(".int-row")))
      .getByRole("button", { name: "Generate Beacon ingest token" }));
    await answerSecret(user, "Beacon ingest token");
    await waitFor(() => expect(within(row()).getByText("tok-first-1")).toBeInTheDocument());
    await user.click(within(row()).getByRole("button", { name: "Rotate Beacon ingest token" }));
    await answerSecret(user, "Beacon ingest token");
    await waitFor(() => expect(said()).toContain("The server is busy."));
    expect(within(row()).getByText("tok-first-1")).toBeInTheDocument();
    expect(snippet()).toHaveTextContent('token: "tok-first-1"');
  });
});
