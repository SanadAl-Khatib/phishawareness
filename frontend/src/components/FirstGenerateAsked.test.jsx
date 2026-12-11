// Phase 8, the fix round of chat 59 - I1b (the manager's N2406, I1's sibling; C17 saw it, chat58_c.md:431): the "are you
// sure?" before a FIRST Generate - the row says "not set", its button "Generate" - spoke of an old value that stops
// working ("Rotate portal service_token? The old value stops working immediately, ...") and named the value by its field
// with only the first underscore replaced. Now it names the value as its row does and speaks of no old value; a
// rotation of a value that is there keeps its question byte for byte. Only fetch and the browser's question are
// replaced (the question answered No: nothing is sent).
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const ROTATE = `POST ${M}/integration/rotate`;

async function integration(set) {
  const asked = vi.fn(() => false);
  vi.stubGlobal("confirm", asked);
  const server = fakeServer({ [`GET ${M}/integration`]: { body: { tenant_id: "t1",
    webhook_url: "http://api.test/api/v1/webhooks/gophish/t1", beacon_url: "http://api.test/api/v1/beacon?tenant=t1",
    webhook_secret_set: set, ingest_token_set: set, portal_service_token_set: set } },
    [`GET ${M}/integration/status`]: NEVER, [`GET ${M}/integration/entra/status`]: NEVER,
    [`GET ${M}/integration/gophish/status`]: NEVER, [`GET ${M}/service-tokens`]: NEVER,
    [`GET ${M}/integration/gophish/campaigns`]: NEVER });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  await screen.findByText("Portal service token");
  return { asked, server, user: userEvent.setup() };
}
const press = (user, label, word) => user.click(within(screen.getByText(label).closest(".int-row"))
  .getByRole("button", { name: `${word} ${label}` }));
afterEach(() => vi.unstubAllGlobals());

test("a first Generate: the question names the value as its row does and speaks of no old value", async () => {
  const { asked, server, user } = await integration(false);
  await press(user, "Portal service token", "Generate");
  await press(user, "Beacon ingest token", "Generate");
  await press(user, "Webhook signing secret", "Generate");
  expect(asked.mock.calls.map((call) => call[0])).toEqual([
    "Generate Portal service token? Its value is shown only once.",
    "Generate Beacon ingest token? Its value is shown only once.",
    "Generate Webhook signing secret? Its value is shown only once.",
  ]);
  expect(server.sent(ROTATE)).toHaveLength(0);                       // answered No: nothing made
});

test("a rotation of a value that is there keeps its question byte for byte", async () => {
  const { asked, user } = await integration(true);
  await press(user, "Portal service token", "Rotate");
  await press(user, "Beacon ingest token", "Rotate");
  expect(asked.mock.calls.map((call) => call[0])).toEqual([
    "Rotate portal service_token? The old value stops working immediately, and the new value is shown only once.",
    "Rotate ingest token? The old value stops working immediately, and the new value is shown only once.",
  ]);
});
