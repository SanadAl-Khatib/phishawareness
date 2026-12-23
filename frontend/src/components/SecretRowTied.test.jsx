// Phase 8, the review's A56b-3 (the accessibility review; WCAG 1.3.1): each secret's row on the Integration tab keeps
// its own rotation failure (R56-5) - but the line was tied to nothing, and the three buttons were "Rotate" alone: a
// screen-reader user who came back by Tab heard "Rotate, button" three times - neither which secret nor that its last
// rotation failed (the alert at the top says a failure once, and is emptied by the next action). Now each button is
// described, while it is shown, by its row's failure - as the console's other repeated buttons are tied to their row
// (Organisations' Open). Changed on purpose (the manager's call N1823): the secret's label was its description too; the
// button is NAMED for its secret now ("Rotate Webhook signing secret" - SecretRowNamed.test.jsx), so the label is no
// longer its description - never read twice. Only fetch is replaced.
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
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
  portal_service_token_set: false, webhook_secret: null, ingest_token: null, portal_service_token: null };
const WEBHOOK = "Webhook signing secret";
const BEACON = "Beacon ingest token";
const PORTAL = "Portal service token";
const rowOf = (label) => screen.getByText(label).closest(".int-row");
const buttonOf = (label) => within(rowOf(label)).getByRole("button", { name: /^(Rotate|Generate) / });   // N1823

// the first rotation's answer is a 200 that is no JSON, after the server made the value; the next ones answer a value
function integration() {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [ROTATE]: { body: { tenant_id: "t1", field: "ingest_token", value: "tok-new" } } });
  const fake = globalThis.fetch;
  let first = true;
  vi.stubGlobal("fetch", async (url, opts = {}) => {
    const rotating = (opts.method || "GET").toUpperCase() === "POST"
      && new URL(String(url), "http://console.test").pathname === `${M}/integration/rotate`;
    if (rotating && first) {
      first = false;
      await fake(url, opts);
      return new Response("<html><body>Proxy</body></html>", { status: 200, headers: { "Content-Type": "text/html" } });
    }
    return fake(url, opts);
  });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return userEvent.setup();
}

describe("each secret's Rotate button is tied to its secret and to its row's failure (A56b-3)", () => {
  // changed on purpose (N1823): each was described by its secret's label - now in its name, read once
  test("while nothing failed a button has no description: its secret is in its name, never read twice", async () => {
    integration();
    await waitFor(() => rowOf(WEBHOOK));
    for (const label of [WEBHOOK, BEACON, PORTAL]) {
      expect(buttonOf(label)).toHaveAccessibleName(new RegExp(`^(Rotate|Generate) ${label}$`));
      expect(buttonOf(label)).not.toHaveAccessibleDescription();
    }
  });

  test("a row's failure is its button's description while it is shown - also once another rotation emptied the "
    + "alert; the other buttons carry only their own names", async () => {
    const user = integration();
    await user.click(within(await waitFor(() => rowOf(WEBHOOK)))
      .getByRole("button", { name: "Rotate Webhook signing secret" }));
    await answerSecret(user, WEBHOOK);
    await waitFor(() => expect(rowOf(WEBHOOK).querySelector(".int-failed")).toHaveTextContent(ROTATED));
    expect(buttonOf(WEBHOOK)).toHaveAccessibleDescription(ROTATED);              // changed on purpose (N1823)
    await user.click(within(rowOf(BEACON)).getByRole("button", { name: "Rotate Beacon ingest token" }));
    await answerSecret(user, BEACON);
    await screen.findByText("tok-new");                // the alert at the top starts clean for it (R56-5)
    expect(buttonOf(WEBHOOK)).toHaveAccessibleDescription(ROTATED);
    expect(buttonOf(BEACON)).not.toHaveAccessibleDescription();
    expect(buttonOf(PORTAL)).not.toHaveAccessibleDescription();
  });
});
