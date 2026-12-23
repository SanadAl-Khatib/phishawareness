// Phase 8 (chat 56, C15 item 3 - C-LAST-2, C14's find; as the manager's N1823 named the secrets' buttons - WCAG 2.4.6,
// 2.5.3): the Integration tab's Copy buttons were all "Copy" - a screen reader's list of buttons (NVDA's Elements list,
// VoiceOver's rotor) read "Copy, Copy, Copy" and could not tell the webhook's address from the beacon's. Each is NAMED
// for what it copies, its own word first as it is seen ("Copy webhook address") - so speech input that says the word
// seen finds it. And (A56c-7, the accessibility review) the word no longer turns to "Copied" for a moment: the line
// under the row says "Copied." - the button's name never changes under a screen reader while it is on it, and the word
// seen is always its name's first. The service token's Copy, on the same tab, the same. Only fetch, the browser's "are
// you sure?" and the clipboard are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { typeOwnCode } from "../test/ownCode.js";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";
import ServiceTokensPanel from "./integration/ServiceTokensPanel.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const WEBHOOK_URL = "http://api.test/api/v1/webhooks/gophish/t1";
const BEACON_URL = "http://api.test/api/v1/beacon?tenant=t1";
const INTEGRATION = { tenant_id: "t1", webhook_url: WEBHOOK_URL, beacon_url: BEACON_URL, webhook_secret_set: true,
  ingest_token_set: true, portal_service_token_set: false, webhook_secret: null, ingest_token: null,
  portal_service_token: null };

function integration() {
  vi.stubGlobal("confirm", () => true);
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [`POST ${M}/integration/rotate`]: (request) => ({ body: { tenant_id: "t1", field: request.json().field,
                                                              value: `new-${request.json().field}` } }) });
  const user = userEvent.setup();               // also gives this window a clipboard
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return user;
}
const addressRow = async (url) => (await screen.findByText(url)).closest(".int-url");
const snippetHead = async () => (await screen.findByText("Landing-page snippet")).closest(".int-snippet-head");
const rotate = async (user, label) => user.click(screen.getByRole("button", { name: `Rotate ${label}` }));
// what is seen on the button is its name's first word (2.5.3)
const seenFirst = (button) => expect(button.getAttribute("aria-label").startsWith(`${button.textContent} `)).toBe(true);

describe("the Integration tab's Copy buttons are named for what they copy, their word first (C-LAST-2)", () => {
  test("the two addresses told apart, and the snippet: each named, the word seen first - no Copy named alone",
    async () => {
      integration();
      const webhook = within(await addressRow(WEBHOOK_URL)).getByRole("button", { name: "Copy webhook address" });
      const beacon = within(await addressRow(BEACON_URL)).getByRole("button", { name: "Copy beacon address" });
      const snippet = within(await snippetHead()).getByRole("button", { name: "Copy Landing-page snippet" });
      for (const button of [webhook, beacon, snippet]) {
        expect(button.textContent).toBe("Copy");
        seenFirst(button);
      }
      expect(screen.queryAllByRole("button", { name: "Copy" })).toHaveLength(0);
    });

  test("a value just shown once is named for its secret - two values shown at once are told apart", async () => {
    const user = integration();
    await screen.findByText(WEBHOOK_URL);
    await rotate(user, "Webhook signing secret");            // one at a time: the next waits for this one's value
    const webhook = (await screen.findByText("new-webhook_secret")).closest(".int-reveal");
    await waitFor(() => expect(screen.getByRole("button", { name: "Rotate Beacon ingest token" }))
      .not.toHaveAttribute("aria-disabled"));
    await rotate(user, "Beacon ingest token");
    const beacon = (await screen.findByText("new-ingest_token")).closest(".int-reveal");
    const first = within(webhook).getByRole("button", { name: "Copy Webhook signing secret" });
    const second = within(beacon).getByRole("button", { name: "Copy Beacon ingest token" });
    for (const button of [first, second]) {
      expect(button.textContent).toBe("Copy");
      seenFirst(button);
    }
    expect(screen.queryAllByRole("button", { name: "Copy" })).toHaveLength(0);
  });

  test("copied: the button keeps its word and its name - \"Copied.\" is said by the line under its row (A56c-7)",
    async () => {
      const user = integration();
      const row = await addressRow(WEBHOOK_URL);
      const button = within(row).getByRole("button", { name: "Copy webhook address" });
      await user.click(button);
      await waitFor(() => expect(row.nextElementSibling.textContent).toBe("Copied."));
      expect(await navigator.clipboard.readText()).toBe(WEBHOOK_URL);
      expect(button.textContent).toBe("Copy");                       // a word that turned would show at once
      expect(button).toHaveAccessibleName("Copy webhook address");
    });
});

describe("the service token shown once, on the same tab: its Copy is named for it too", () => {
  const TOKENS = `${M}/service-tokens`;
  const SECRET = "pa_svc_" + "A".repeat(43);
  const MADE = { id: "st9", name: "Recompute job", scopes: ["scores:recompute"], expires_at: "2027-10-09T09:00:00Z",
                 token: SECRET };

  test("\"Copy New service token\" - the word seen first; copied, it keeps its word and its name (the panel's line "
    + "says so)", async () => {
    fakeServer({ [`GET ${TOKENS}`]: { body: [] }, [`POST ${TOKENS}`]: { status: 201, body: MADE } });
    const user = userEvent.setup();
    render(<ServiceTokensPanel tenantId="t1" />);
    await user.click(await screen.findByRole("button", { name: "+ New token" }));
    await user.type(screen.getByLabelText("Name"), "Recompute job");
    await user.click(screen.getByRole("checkbox", { name: /Recompute scores/ }));
    await typeOwnCode(user);
    await user.click(screen.getByRole("button", { name: "Make token" }));
    await screen.findByLabelText("New service token");
    const copy = screen.getByRole("button", { name: "Copy New service token" });
    expect(copy.textContent).toBe("Copy");
    seenFirst(copy);
    await user.click(copy);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(
      "Copied to the clipboard. Keep it safe - you will not see it again."));
    expect(await navigator.clipboard.readText()).toBe(SECRET);
    expect(copy.textContent).toBe("Copy");
    expect(copy).toHaveAccessibleName("Copy New service token");
    expect(screen.queryAllByRole("button", { name: /^Cop(y|ied)$/ })).toHaveLength(0);
  });
});
