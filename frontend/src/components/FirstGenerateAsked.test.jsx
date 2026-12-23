// Phase 8, the fix round of chat 59 - I1b (the manager's N2406, I1's sibling; C17 saw it, chat58_c.md:431): the "are you
// sure?" before a FIRST Generate - the row says "not set", its button "Generate" - spoke of an old value that stops
// working ("Rotate portal service_token? The old value stops working immediately, ...") and named the value by its field
// with only the first underscore replaced. Now it names the value as its row does and speaks of no old value.
// Changed on purpose (N3923, the user's word at the gate of 23 December 2026): the question is a dialog that asks for a
// code too, no longer the browser's own; a rotation names its value as its row does as well ("portal service_token" is
// gone), and what it says of the old value is kept byte for byte. Only fetch is replaced; each dialog is left by Cancel.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { secretDialog } from "../test/ownCode.js";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ROTATE = `POST ${M}/integration/rotate`;

async function integration(set) {
  const server = fakeServer({ [`GET ${M}/integration`]: { body: { tenant_id: "t1",
    webhook_url: "http://api.test/api/v1/webhooks/gophish/t1", beacon_url: "http://api.test/api/v1/beacon?tenant=t1",
    webhook_secret_set: set, ingest_token_set: set, portal_service_token_set: set } },
    [`GET ${M}/integration/status`]: NEVER, [`GET ${M}/integration/entra/status`]: NEVER,
    [`GET ${M}/integration/gophish/status`]: NEVER, [`GET ${M}/service-tokens`]: NEVER,
    [`GET ${M}/integration/gophish/campaigns`]: NEVER });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  await screen.findByText("Portal service token");
  return { server, user: userEvent.setup() };
}
// the question of a row's button, as it is read: its title and what it is described by - answered Cancel
async function questionOf(user, label, word) {
  await user.click(within(screen.getByText(label).closest(".int-row")).getByRole("button", { name: `${word} ${label}` }));
  const dialog = await secretDialog(label);
  const words = `${within(dialog).getByRole("heading").textContent} `
    + document.getElementById(dialog.getAttribute("aria-describedby")).textContent;
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  return words;
}

test("a first Generate: the question names the value as its row does and speaks of no old value", async () => {
  const { server, user } = await integration(false);
  for (const label of ["Portal service token", "Beacon ingest token", "Webhook signing secret"]) {
    expect(await questionOf(user, label, "Generate")).toBe(`Generate ${label}? Its value is shown only once.`);
  }
  expect(server.sent(ROTATE)).toHaveLength(0);                       // answered Cancel: nothing made
});

test("a rotation of a value that is there says that the old one stops working", async () => {
  const { server, user } = await integration(true);
  for (const label of ["Portal service token", "Beacon ingest token", "Webhook signing secret"]) {
    expect(await questionOf(user, label, "Rotate")).toBe(`Rotate ${label}? `
      + "The old value stops working immediately, and the new value is shown only once.");
  }
  expect(server.sent(ROTATE)).toHaveLength(0);
});
