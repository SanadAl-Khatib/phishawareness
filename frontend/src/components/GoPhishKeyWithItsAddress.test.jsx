// Chat 77 (N3986; the check of c77/mend-calls): the address went with a save only when it had been edited. A key pasted
// for the address on the screen was then saved beside another one that a second administrator had saved meanwhile, and
// the connection test sent it there at once. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import { fakeServer } from "../test/server.js";
import GoPhishSyncPanel from "./integration/GoPhishSyncPanel.jsx";

const GP = "/api/v1/tenants/t1/manage/integration/gophish";
const OURS = { configured: true, base_url: "https://gp.acme.test:3333", reachable: true, campaign_count: 2, error: null,
  api_key_set: true, source: "tenant", verify_tls: true, verify_tls_override: null };

async function saved(status, { key = "" } = {}) {
  const server = fakeServer({ [`GET ${GP}/status`]: { body: status }, [`POST ${GP}/config`]: { body: status } });
  render(<main><GoPhishSyncPanel tenantId="t1" role="org_admin" /></main>);
  const user = userEvent.setup();
  await screen.findByText(/^connected to/);
  if (key) await user.type(screen.getByLabelText(/API key/), key);
  await user.click(screen.getByRole("button", { name: /^Save/ }));
  await waitFor(() => expect(server.sent(`POST ${GP}/config`)).toHaveLength(1));
  return server.sent(`POST ${GP}/config`)[0].json();
}

test("a key goes with the address it was typed for", async () => {
  expect(await saved(OURS, { key: "k-new" })).toEqual({ verify_tls: null, base_url: OURS.base_url, api_key: "k-new" });
});

test("the server's own address is not saved as the organisation's: the key goes with none of its own", async () => {
  expect(await saved({ ...OURS, source: "server" }, { key: "k-new" }))
    .toEqual({ verify_tls: null, base_url: "", api_key: "k-new" });
});

// N4044 (chat 79): an address whose key was dropped, or never set, has no source: the key went alone, and a second
// administrator's address saved meanwhile was sent it at once
test("a key typed for an address that has none yet goes with it too", async () => {
  expect(await saved({ ...OURS, source: null, api_key_set: false, configured: false }, { key: "k-new" }))
    .toEqual({ verify_tls: null, base_url: OURS.base_url, api_key: "k-new" });
});

test("a key typed while no address is shown says so", async () => {
  expect(await saved({ ...OURS, source: null, base_url: "", api_key_set: false, configured: false }, { key: "k-new" }))
    .toEqual({ verify_tls: null, base_url: "", api_key: "k-new" });
});

test("a save without a key says nothing of an address that was not edited", async () => {
  expect(await saved(OURS)).toEqual({ verify_tls: null });
});
