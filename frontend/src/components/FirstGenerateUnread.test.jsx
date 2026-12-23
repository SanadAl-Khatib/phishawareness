// Phase 8, the user's Gate 2 choice I1 (N1564, N1712): a FIRST Generate - its row said "not set", its button
// "Generate" - whose answer cannot be read (C-4: the server made the value, its answer was a proxy's page) was said as
// a rotation: "... the old value no longer works. Rotate again to get one you can copy." There was no old value, and
// nothing had been rotated. Now it speaks of no old value, and the row says at once what the page knows the server
// holds - "configured", its button "Rotate" - so the line's "Rotate it" names the button beside it, re-read or not.
// A rotation of a value that was there keeps its sentence byte for byte - also where the value was made and shown in
// this page and the page's re-read has not come. A refusal made nothing: the row stays as it was, and the dialog that
// asks for the code says it (N3923). Only fetch is replaced.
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
const FIRST = "A value was made, but the server's answer could not be read, so it cannot be shown. Rotate it to get "
  + "one you can copy.";
const ROTATED = "A new value was made, but the server's answer could not be read, so it cannot be shown - the old "
  + "value no longer works. Rotate again to get one you can copy.";
const INTEGRATION = (ingest) => ({ tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: ingest,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null });
const PAGE = () => new Response("<html><body>Proxy</body></html>", { status: 200,
                                                                     headers: { "Content-Type": "text/html" } });
const VALUE = (value) => ({ body: { tenant_id: "t1", field: "ingest_token", value } });
const said = () => screen.getAllByRole("alert").map((r) => r.textContent).join(" | ");
const row = () => screen.getByText("Beacon ingest token").closest(".int-row");
const status = () => row().querySelector(".int-status");

// the page's reads in turn (NEVER: a re-read that does not come), and the rotation's answers in turn: an answer the
// fake server gives, or PAGE - a 200 that is no JSON, after the fake server made the change
function integration(reads, rotations) {
  fakeServer({ [READ]: reads, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [ROTATE]: rotations.map((r) => (r === PAGE ? { body: {} } : r)) });
  const fake = globalThis.fetch;
  let n = 0;
  vi.stubGlobal("fetch", async (url, opts = {}) => {
    const rotating = (opts.method || "GET").toUpperCase() === "POST"
      && new URL(String(url), "http://console.test").pathname === `${M}/integration/rotate`;
    if (rotating && rotations[Math.min(n++, rotations.length - 1)] === PAGE) {
      await fake(url, opts);
      return PAGE();
    }
    return fake(url, opts);
  });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return userEvent.setup();
}
async function press(user, word) {
  await user.click(within(await screen.findByText("Beacon ingest token").then((t) => t.closest(".int-row")))
    .getByRole("button", { name: `${word} Beacon ingest token` }));
  await answerSecret(user, "Beacon ingest token");
}

describe("a first Generate whose answer cannot be read speaks of no old value (I1)", () => {
  test("its line: a value was made, rotate it - the row says configured, its button Rotate, as the line is said",
    async () => {
      const user = integration([{ body: INTEGRATION(false) }, NEVER], [PAGE]);    // the page's re-read never comes
      await press(user, "Generate");
      await waitFor(() => expect(said()).toContain(FIRST));
      expect(row().querySelector(".int-failed")).toHaveTextContent(FIRST);
      expect(said()).not.toMatch(/old value|Rotate again/);
      expect(row()).not.toHaveTextContent(/old value|Rotate again/);
      // what the server holds, known without its re-read: the line's "Rotate it" names the button beside it
      expect(status()).toHaveTextContent(/^. configured$/);
      const button = within(row()).getByRole("button", { name: "Rotate Beacon ingest token" });
      expect(button).toHaveAccessibleDescription(FIRST);
      expect(within(row()).queryByRole("button", { name: /^Generate/ })).toBeNull();
    });

  test("a value made and shown here, its re-read not come: the row says configured - its rotation unread keeps the "
    + "rotation's sentence byte for byte (the value shown no longer works)", async () => {
    const user = integration([{ body: INTEGRATION(false) }, NEVER], [VALUE("tok-first-1"), PAGE]);
    await press(user, "Generate");
    await waitFor(() => expect(within(row()).getByText("tok-first-1")).toBeInTheDocument());
    expect(status()).toHaveTextContent(/^. configured$/);
    await press(user, "Rotate");
    await waitFor(() => expect(said()).toContain(ROTATED));
    expect(row().querySelector(".int-failed")).toHaveTextContent(ROTATED);
    expect(within(row()).queryByText("tok-first-1")).toBeNull();
    expect(said()).not.toContain(FIRST);
  });

  test("a rotation of a value the page read: the rotation's sentence, byte for byte", async () => {
    const user = integration([{ body: INTEGRATION(true) }], [PAGE]);
    await press(user, "Rotate");
    await waitFor(() => expect(said()).toContain(ROTATED));
    expect(row().querySelector(".int-failed")).toHaveTextContent(ROTATED);
    expect(said()).not.toContain(FIRST);
  });

  test("a first Generate refused - nothing made: the row stays not set, its button Generate", async () => {
    const user = integration([{ body: INTEGRATION(false) }, NEVER],
                             [{ status: 503, body: { detail: "The server is busy." } }]);
    await press(user, "Generate");
    await waitFor(() => expect(said()).toContain("The server is busy."));
    expect(status()).toHaveTextContent(/^. not set$/);
    expect(within(row()).getByRole("button", { name: "Generate Beacon ingest token" })).toBeInTheDocument();
  });
});
