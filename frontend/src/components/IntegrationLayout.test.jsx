// Phase 8, F2 (his 1.2): the Integration tab in an order that reads - how the sources are doing; then GoPhish, ONE
// labelled section: its sync, its campaign control and its webhook as panels with headings one level under the
// section's; then the directory, the landing-page beacon, the portal's token and the service tokens. Our service
// tokens stay (his older page has none: it predates Phase 6a-1). Only fetch is replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import { css, rulesFor } from "../test/css.js";
import { part } from "../test/documents.js";
import { fakeServer } from "../test/server.js";
import Integration from "./Integration.jsx";

const M = "/api/v1/tenants/t1/manage";
const NEVER = () => new Promise(() => {});
const INTEGRATION = { tenant_id: "t1", webhook_url: "http://api.test/api/v1/webhooks/gophish/t1",
  beacon_url: "http://api.test/api/v1/beacon?tenant=t1", webhook_secret_set: true, ingest_token_set: false,
  portal_service_token_set: true, webhook_secret: null, ingest_token: null, portal_service_token: null };
const GOPHISH_LINE = "Your GoPhish server: its campaigns read and started from here, its events sent here by its webhook.";

async function integration(role = "org_admin") {
  fakeServer({ [`GET ${M}/integration`]: { body: INTEGRATION }, [`GET ${M}/integration/status`]: NEVER,
               [`GET ${M}/integration/entra/status`]: NEVER, [`GET ${M}/integration/gophish/status`]: NEVER,
               [`GET ${M}/service-tokens`]: NEVER });
  render(<main><Integration tenantId="t1" role={role} /></main>);
  return screen.findByRole("region", { name: "GoPhish" });
}
const headings = () => screen.getAllByRole("heading").map((h) => `${h.tagName} ${h.textContent}`);

describe("the Integration tab, in sections (F2)", () => {
  test("GoPhish is one section, named by its heading, with its line - its three panels headed under it", async () => {
    const section = await integration();
    expect(section.tagName).toBe("SECTION");
    expect(within(section).getByRole("heading", { level: 2, name: "GoPhish" })).toBeInTheDocument();
    expect(within(section).getByText(GOPHISH_LINE)).toBeInTheDocument();
    expect(within(section).getAllByRole("heading", { level: 3 }).map((h) => h.textContent))
      .toEqual(["GoPhish sync", "GoPhish campaign control", "GoPhish webhook"]);
  });

  test("the page reads in order: the sources' status, GoPhish and its three, the directory, the beacon, the portal, "
    + "the service tokens", async () => {
    await integration();
    expect(headings()).toEqual(["H2 Connection status", "H2 GoPhish", "H3 GoPhish sync",
      "H3 GoPhish campaign control", "H3 GoPhish webhook", "H2 Directory sync", "H2 Landing-page beacon",
      "H2 Awareness & Remediation Portal", "H2 Service tokens for scripts"]);
  });

  test("an operator's is the same, without the administrators' service tokens", async () => {
    await integration("operator");
    expect(headings()).toEqual(["H2 Connection status", "H2 GoPhish", "H3 GoPhish sync",
      "H3 GoPhish campaign control", "H3 GoPhish webhook", "H2 Directory sync", "H2 Landing-page beacon",
      "H2 Awareness & Remediation Portal"]);
  });

  // chat 75, H-6 (N3846): on a new install nothing the script tells arrives from a page at another address, and only the
  // guides said why. The panel says it with the guides' warning: such an address is never one on the console's own domain
  test("the beacon's panel says which pages the server listens to", async () => {
    await integration();
    const panel = screen.getByRole("heading", { name: "Landing-page beacon" }).closest(".panel");
    expect(panel.textContent.replace(/\s+/g, " ")).toContain("The server takes them only from pages at an address in "
      + "CORS_ORIGINS (in backend/.env), so a landing page at another address must be listed there; never list one on the "
      + "console's own host or domain (docs/GoPhish_Integration.md, section 5).");
    const guide = part("docs/GoPhish_Integration.md", "## 5. ");
    expect(guide).toContain("you can add its address (such as `https://sim.example.org`) to `CORS_ORIGINS` in `backend/.env`");
    expect(guide).toContain("Never add an address on the console's own host or domain");
  });

  test("its look: the section's panels apart as the page's are; its name between the page's and a panel's", () => {
    expect(rulesFor(".int-section")).toMatch(/display:\s*flex/);
    expect(rulesFor(".int-section")).toMatch(/flex-direction:\s*column/);
    expect(rulesFor(".int-section")).toMatch(/gap:\s*16px/);                 // as .int-wrap's
    expect(rulesFor(".int-wrap")).toMatch(/gap:\s*16px/);
    expect(rulesFor(".int-section-head h2")).toMatch(/font-size:\s*16px/);   // the page's name 20, a panel's 14
    expect(rulesFor(".int-section-head h2")).toMatch(/margin:\s*0/);
    expect(rulesFor(".int-section-head p")).toMatch(/color:\s*var\(--text-dim\)/);
    expect(css).toMatch(/\.panel-head h2, \.panel-head h3 \{/);               // a panel's h3 looks as its h2 did
  });
});
