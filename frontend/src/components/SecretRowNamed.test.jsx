// Phase 8, the manager's call N1823 (the accessibility review's A56b-3, its second half; WCAG 2.4.6, 2.5.3): the
// Integration tab's three secret buttons were "Rotate", "Rotate" and "Generate" - A56b-3 tied each to its secret by
// its DESCRIPTION, so a screen reader's list of buttons (NVDA's Elements list, VoiceOver's rotor), which reads names
// only, still could not tell them apart. Now each is NAMED for its secret, its own word first as it is seen: "Rotate
// Webhook signing secret", "Generate Portal service token". The words on the buttons stay as they were. Changed on
// purpose (N3924, the gate of 23 December 2026): the button opens a dialog that asks for a code, and while the value is
// made it is the dialog's button that says "Rotating..."; the row's keeps its name. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { answerSecret } from "../test/ownCode.js";
import { deferred, fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: true,
  portal_service_token_set: false, webhook_secret: null, ingest_token: null, portal_service_token: null };
const WEBHOOK = "Webhook signing secret";
const BEACON = "Beacon ingest token";
const PORTAL = "Portal service token";
const rowOf = (label) => screen.getByText(label).closest(".int-row");
// the row's own button: the last of its row (a revealed value's Copy comes before it)
const buttonOf = (label) => within(rowOf(label)).getAllByRole("button").at(-1);

function integration(rotate = NEVER) {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [`POST ${M}/integration/rotate`]: rotate });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return userEvent.setup();
}

describe("each secret's button is named for its secret, its own word first (N1823)", () => {
  test("Rotate <the secret>, or Generate <the secret> for one not set - the words on the buttons as they were",
    async () => {
      integration();
      await waitFor(() => rowOf(WEBHOOK));
      expect([WEBHOOK, BEACON, PORTAL].map((label) => buttonOf(label).textContent))
        .toEqual(["Rotate", "Rotate", "Generate"]);
      expect(buttonOf(WEBHOOK)).toHaveAccessibleName("Rotate Webhook signing secret");
      expect(buttonOf(BEACON)).toHaveAccessibleName("Rotate Beacon ingest token");
      expect(buttonOf(PORTAL)).toHaveAccessibleName("Generate Portal service token");
    });

  test("while the value is made the dialog's button says so: Rotating... - every row's button keeps its name",
    async () => {
      const held = deferred();
      const user = integration(() => held.promise);
      await user.click(within(await waitFor(() => rowOf(WEBHOOK)))
        .getByRole("button", { name: "Rotate Webhook signing secret" }));
      const dialog = await answerSecret(user, WEBHOOK);
      await within(dialog).findByRole("button", { name: "Rotating..." });
      expect(buttonOf(WEBHOOK)).toHaveAccessibleName("Rotate Webhook signing secret");
      expect(buttonOf(BEACON)).toHaveAccessibleName("Rotate Beacon ingest token");
      expect(buttonOf(PORTAL)).toHaveAccessibleName("Generate Portal service token");
      held.resolve({ body: { tenant_id: "t1", field: "webhook_secret", value: "whsec-1" } });
      expect(await within(rowOf(WEBHOOK)).findByText("whsec-1")).toBeInTheDocument();
      expect(buttonOf(WEBHOOK)).toHaveAccessibleName("Rotate Webhook signing secret");
    });
});
