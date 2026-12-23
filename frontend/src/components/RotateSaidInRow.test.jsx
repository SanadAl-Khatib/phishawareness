// Phase 8, the accessibility re-review's A-1, the console's case (C-4's sentence): a rotation that fails - refused, or
// made with an answer that cannot be read ("... Rotate again to get one you can copy.") - was said only in the alert
// line at the top of the Integration tab, out of sight of the Rotate button pressed further down. A refusal must be
// SEEN where the person looks, and the focus stays where it is (the manager's call): its words are shown in the
// secret's own row too, under its button, until that row has a new value; the alert at the top says them once, as before
// (the row's line is no live region). Changed on purpose (N3923, the gate of 23 December 2026): Rotate opens a dialog
// that asks for a code, so a refusal is seen there, beside the button pressed, and the row and the alert at the top say
// nothing of it - nothing was made. A value made with an answer that cannot be read is said as before. Only fetch is
// replaced.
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
const ROTATED = "A new value was made, but the server's answer could not be read, so it cannot be shown - the old "
  + "value no longer works. Rotate again to get one you can copy.";
const BUSY = { status: 503, body: { detail: "The server is busy." } };
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null };
const VALUE = (value) => ({ body: { tenant_id: "t1", field: "webhook_secret", value } });
const PAGE = "page";
const rowOf = (label) => screen.getByText(label).closest(".int-row");
const alerts = () => screen.getAllByRole("alert").map((r) => r.textContent).join(" | ");

// the rotation's answers in turn: an answer of the fake server, or PAGE - a 200 that is no JSON, after the server
// made the value
function integration(rotations) {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [ROTATE]: rotations.map((r) => (r === PAGE ? VALUE("made") : r)) });
  const fake = globalThis.fetch;
  let n = 0;
  vi.stubGlobal("fetch", async (url, opts = {}) => {
    const rotating = (opts.method || "GET").toUpperCase() === "POST"
      && new URL(String(url), "http://console.test").pathname === `${M}/integration/rotate`;
    if (rotating && rotations[Math.min(n++, rotations.length - 1)] === PAGE) {
      await fake(url, opts);
      return new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } });
    }
    return fake(url, opts);
  });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return userEvent.setup();
}
async function rotateWebhook(user) {
  const button = within(await waitFor(() => rowOf("Webhook signing secret")))
    .getByRole("button", { name: "Rotate Webhook signing secret" });               // named for its secret (N1823)
  await user.click(button);
  return { button, dialog: await answerSecret(user, "Webhook signing secret") };
}

describe("a rotation's failure is seen where its button is (A-1, the console)", () => {
  test("made but unread: \"Rotate again\" in its own row, under its button - and in the alert, once", async () => {
    const user = integration([PAGE]);
    await rotateWebhook(user);
    await waitFor(() => expect(within(rowOf("Webhook signing secret")).getByText(ROTATED)).toBeInTheDocument());
    await waitFor(() => expect(alerts()).toContain(ROTATED));       // a moment later: once the dialog has gone (N3925)
    const line = within(rowOf("Webhook signing secret")).getByText(ROTATED);
    expect(line).not.toHaveAttribute("role");
    expect(line.closest("[aria-live], [role='alert'], [role='status']")).toBeNull();
  });

  test("refused: its words in the dialog, beside the button pressed - once: no row says them, nor the page's alert",
    async () => {
      const user = integration([BUSY]);
      const { dialog } = await rotateWebhook(user);
      await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("The server is busy."));
      expect(screen.getAllByText("The server is busy.")).toHaveLength(1);
      await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
      expect(screen.queryByText("The server is busy.")).toBeNull();
    });

  test("the focus is back on the button pressed", async () => {
    const user = integration([PAGE]);
    const { button } = await rotateWebhook(user);
    await waitFor(() => expect(within(rowOf("Webhook signing secret")).getByText(ROTATED)).toBeInTheDocument());
    expect(button).toHaveFocus();
  });

  test("only that row says it: the other secrets' rows say nothing", async () => {
    const user = integration([PAGE]);
    await rotateWebhook(user);
    await waitFor(() => expect(within(rowOf("Webhook signing secret")).getByText(ROTATED)).toBeInTheDocument());
    expect(within(rowOf("Beacon ingest token")).queryByText(ROTATED)).toBeNull();
    expect(within(rowOf("Portal service token")).queryByText(ROTATED)).toBeNull();
  });

  test("tried again: the row's line goes - a rotation that is read shows its value, and no failure", async () => {
    const user = integration([PAGE, VALUE("whsec-new-1")]);
    await rotateWebhook(user);
    await waitFor(() => expect(within(rowOf("Webhook signing secret")).getByText(ROTATED)).toBeInTheDocument());
    await rotateWebhook(user);
    await waitFor(() => expect(within(rowOf("Webhook signing secret")).getByText("whsec-new-1")).toBeInTheDocument());
    expect(within(rowOf("Webhook signing secret")).queryByText(ROTATED)).toBeNull();
  });
});
