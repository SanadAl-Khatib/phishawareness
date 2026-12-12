// Phase 8, the review's A56b-8 (the accessibility review; the manager's call N1818; WCAG 4.1.3): the Integration tab's
// Copy buttons - the webhook's and the beacon's addresses, the landing-page snippet, a rotated secret's value shown
// once - said nothing when the browser could not copy (no clipboard on a page not served over HTTPS, or a refusal): the
// failure was dropped, and "Copied" showed on the button for a moment, in no live region. Now each says both outcomes
// in the house's words, as the console's other Copy buttons (the two-step key's, the recovery codes') and the portal's
// do - "Copied.", or how to copy it by hand - in a status region under its own row, there from the start; the value
// stays on screen to be selected. A new value starts with nothing said: words about the old one are never left beside
// it. Only fetch, the browser's "are you sure?" and the clipboard are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const WEBHOOK_URL = "http://api.test/api/v1/webhooks/gophish/t1";
const BEACON_URL = "http://api.test/api/v1/beacon?tenant=t1";
const INTEGRATION = { tenant_id: "t1", webhook_url: WEBHOOK_URL, beacon_url: BEACON_URL, webhook_secret_set: true,
  ingest_token_set: true, portal_service_token_set: false, webhook_secret: null, ingest_token: null,
  portal_service_token: null };
const BEACON = "Beacon ingest token";
const rotated = (value) => ({ body: { tenant_id: "t1", field: "ingest_token", value } });
const lineUnder = (row) => row.nextElementSibling;
const says = (row, words) => waitFor(() => expect(lineUnder(row).textContent).toBe(words));

function integration() {
  vi.stubGlobal("confirm", () => true);
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER,
    [`POST ${M}/integration/rotate`]: [rotated("tok-1"), rotated("tok-2")] });
  const user = userEvent.setup();               // also gives this window a clipboard
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return user;
}
const addressRow = async (url) => (await screen.findByText(url)).closest(".int-url");
const snippetHead = async () => (await screen.findByText("Landing-page snippet")).closest(".int-snippet-head");
const rotateBeacon = async (user) => user.click(within((await screen.findByText(BEACON)).closest(".int-row"))
  .getByRole("button", { name: /^Rotate/ }));

describe("the Integration tab's Copy buttons say what they did, under their own row (A56b-8, N1818)", () => {
  test("the webhook's address: Copy puts it on the clipboard and says so in the line under its row - a status "
    + "region there before anything is said", async () => {
    const user = integration();
    const row = await addressRow(WEBHOOK_URL);
    expect(lineUnder(row)).toHaveAttribute("role", "status");
    expect(lineUnder(row)).toBeEmptyDOMElement();
    await user.click(within(row).getByRole("button", { name: "Copy webhook address" }));        // C-LAST-2's name
    await says(row, "Copied.");
    expect(await navigator.clipboard.readText()).toBe(WEBHOOK_URL);
    // copied again, said again: the line is emptied first (the house's useSaid) - the same words twice are heard twice
    // (the button's word stays "Copy" - A56c-7)
    await user.click(within(row).getByRole("button", { name: "Copy webhook address" }));
    await waitFor(() => expect(lineUnder(row)).toBeEmptyDOMElement());
    await says(row, "Copied.");
  });

  test("a browser that refuses to copy says how to do it by hand - each address stays on screen to be selected",
    async () => {
      const user = integration();
      vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
      for (const [url, name] of [[WEBHOOK_URL, "Copy webhook address"], [BEACON_URL, "Copy beacon address"]]) {
        const row = await addressRow(url);
        await user.click(within(row).getByRole("button", { name }));
        await says(row, "Could not copy it - select the address and copy it yourself.");
        expect(within(row).getByText(url)).toBeInTheDocument();
      }
    });

  test("so does a browser without a clipboard (a page not served over HTTPS) - the snippet's Copy", async () => {
    const user = integration();
    const head = await snippetHead();
    const real = Object.getOwnPropertyDescriptor(navigator, "clipboard");
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    try {
      await user.click(within(head).getByRole("button", { name: "Copy Landing-page snippet" }));
      await says(head, "Could not copy it - select the snippet and copy it yourself.");
    } finally {
      if (real) Object.defineProperty(navigator, "clipboard", real);
      else delete navigator.clipboard;
    }
  });

  test("a rotated secret's value, shown once: refused, its Copy says so - and the value stays to be selected",
    async () => {
      const user = integration();
      await rotateBeacon(user);
      const reveal = (await screen.findByText("tok-1")).closest(".int-reveal");
      expect(lineUnder(reveal)).toHaveAttribute("role", "status");
      vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
      await user.click(within(reveal).getByRole("button", { name: `Copy ${BEACON}` }));
      await says(reveal, "Could not copy it - select the value and copy it yourself.");
      expect(within(reveal).getByText("tok-1")).toBeInTheDocument();
    });

  test("a new value starts with nothing said: \"Copied.\" of the old value - and of the snippet that held it - is "
    + "not left beside the new one", async () => {
    const user = integration();
    await rotateBeacon(user);
    const first = (await screen.findByText("tok-1")).closest(".int-reveal");
    await user.click(within(first).getByRole("button", { name: `Copy ${BEACON}` }));
    await says(first, "Copied.");
    const head = await snippetHead();
    await user.click(within(head).getByRole("button", { name: "Copy Landing-page snippet" }));
    await says(head, "Copied.");
    expect(await navigator.clipboard.readText()).toContain('token:    "tok-1"');
    await rotateBeacon(user);
    const second = (await screen.findByText("tok-2")).closest(".int-reveal");
    expect(lineUnder(second)).toHaveAttribute("role", "status");
    expect(lineUnder(second)).toBeEmptyDOMElement();
    const headNow = await snippetHead();
    expect(within(headNow.closest(".int-snippet")).getByRole("region").textContent).toContain('token:    "tok-2"');
    expect(lineUnder(headNow)).toHaveAttribute("role", "status");
    expect(lineUnder(headNow)).toBeEmptyDOMElement();
  });
});
