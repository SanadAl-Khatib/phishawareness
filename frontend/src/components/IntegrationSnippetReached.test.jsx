// Phase 8, the fifth browser look's B5-3 (N1733 answered): on Manage > Integration the landing-page snippet - code, which
// keeps its lines - scrolled sideways inside its `<pre>` at 320 px (542 of 233 px, `overflow-x: auto`), a box the
// keyboard could not reach: its hidden part was out of a keyboard user's sight (axe's `scrollable-region-focusable`,
// serious). Now it scrolls in a box as the console's tables do (ScrollBox): a region named by the snippet's label, in
// the Tab order after Copy - Tab to it, then the arrow keys scroll it; the code keeps its lines. jsdom draws no layout:
// the box's rules are read from the stylesheet. Only fetch is replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { declsOf, outside } from "../test/css.js";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
  portal_service_token_set: true };

async function integration() {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
    [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
    [`GET ${M}/service-tokens`]: NEVER, [`GET ${M}/integration/gophish/campaigns`]: NEVER });
  render(<main><Integration tenantId="t1" role="org_admin" /></main>);
  return screen.findByRole("region", { name: "Landing-page snippet" });
}

describe("the landing-page snippet scrolls in a box the keyboard reaches (B5-3)", () => {
  test("a region named by the snippet's label, in the Tab order, holding the code with its lines", async () => {
    const box = await integration();
    expect(box).toHaveAttribute("tabindex", "0");
    const code = box.querySelector("pre");
    expect(code).not.toBeNull();
    expect(code.textContent).toMatch(/^<script>\n {2}window\.PHISH_BEACON = \{\n/);
    expect(code.textContent).toContain('tenantId: "t1"');
  });

  test("Tab reaches it after the snippet's Copy", async () => {
    const box = await integration();
    const user = userEvent.setup();
    within(box.closest(".int-snippet")).getByRole("button", { name: /^Copy/ }).focus();
    await user.tab();
    expect(box).toHaveFocus();
  });

  test("the box scrolls, its frame with it - the code inside it keeps its lines and scrolls no box of its own", () => {
    expect(declsOf(outside(), ".scroll-x")).toMatch(/overflow-x:\s*auto/);
    expect(declsOf(outside(), ".int-snippet-box")).toMatch(/border:\s*1px solid var\(--line\)/);
    const code = declsOf(outside(), ".int-snippet pre");
    expect(code).not.toMatch(/overflow/);
    expect(code).not.toMatch(/white-space:\s*(pre-wrap|normal)/);
  });
});
