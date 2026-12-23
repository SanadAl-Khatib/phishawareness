// Phase 8, the small re-review's R56-5 (the React review): A-1 shows a rotation's failure in the secret's own row "until
// that row is tried again" - but the page kept ONE such line, and every rotation emptied it: after the webhook secret's
// rotation whose answer could not be read (the new secret made, the old one in GoPhish dead - the row says so), rotating
// the beacon token took that line away, and the webhook row showed "configured" and Rotate with nothing else while
// GoPhish still signed with the dead secret. A second failure in another row replaced the first row's line too. Now
// each row keeps its own line until it has a new value; the alert line at the top still starts clean for each action.
// Changed on purpose (N3923, the gate of 23 December 2026): a refusal makes nothing, and the dialog that asks for the
// code says it - so a row's line is never taken away, or replaced, by a try that was refused. Only fetch is replaced.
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
const VALUE = (field, value) => ({ body: { tenant_id: "t1", field, value } });
const PAGE = "page";
const WEBHOOK = "Webhook signing secret";
const BEACON = "Beacon ingest token";
const rowOf = (label) => screen.getByText(label).closest(".int-row");
const lineOf = (label) => rowOf(label).querySelector(".int-failed");

// the rotation's answers in turn: an answer of the fake server, or PAGE - a 200 that is no JSON, after the server
// made the value
function integration(rotations) {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [ROTATE]: rotations.map((r) => (r === PAGE ? VALUE("webhook_secret", "made") : r)) });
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
async function rotate(user, label) {
  // named for its secret (N1823)
  await user.click(within(await waitFor(() => rowOf(label))).getByRole("button", { name: `Rotate ${label}` }));
  return answerSecret(user, label);
}

describe("each secret's row keeps its own failure until that row has a new value (R56-5)", () => {
  test("the webhook secret made but unread, then the beacon token rotated: the webhook row still says it", async () => {
    const user = integration([PAGE, VALUE("ingest_token", "tok-new")]);
    await rotate(user, WEBHOOK);
    await waitFor(() => expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED));
    await rotate(user, BEACON);
    await waitFor(() => expect(within(rowOf(BEACON)).getByText("tok-new")).toBeInTheDocument());
    expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED);
    expect(lineOf(BEACON)).toBeNull();
  });

  test("a second failure in another row: each row says its own", async () => {
    const user = integration([PAGE, PAGE]);
    await rotate(user, WEBHOOK);
    await waitFor(() => expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED));
    await rotate(user, BEACON);
    await waitFor(() => expect(lineOf(BEACON)).toHaveTextContent(ROTATED));
    expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED);
  });

  test("the row tried again and refused: the dialog says it, and the row still says what happened before", async () => {
    const user = integration([PAGE, BUSY]);
    await rotate(user, WEBHOOK);
    await waitFor(() => expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED));
    const dialog = await rotate(user, WEBHOOK);
    await waitFor(() => expect(within(dialog).getByRole("alert")).toHaveTextContent("The server is busy."));
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED);
  });

  test("the row tried again starts clean: its line goes with an answer that is read", async () => {
    const user = integration([PAGE, VALUE("webhook_secret", "whsec-new")]);
    await rotate(user, WEBHOOK);
    await waitFor(() => expect(lineOf(WEBHOOK)).toHaveTextContent(ROTATED));
    await rotate(user, WEBHOOK);
    await waitFor(() => expect(within(rowOf(WEBHOOK)).getByText("whsec-new")).toBeInTheDocument());
    expect(lineOf(WEBHOOK)).toBeNull();
  });
});
