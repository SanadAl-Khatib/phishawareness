// Phase 8, S2: axe-core checks drawn screens (WCAG 2.2 AA rules and axe's best practices). The helper fails
// on what it finds; a rule a later Phase 8 item fixes may be skipped only with its reason.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { expectAccessible } from "./test/axe.js";
import { accountBlock, fakeServer, signIn } from "./test/server.js";

describe("the check itself", () => {
  test("fails on a picture without a text alternative", async () => {
    render(<main><h1>Page</h1><img src="data:," /></main>);
    await expect(expectAccessible(document.body)).rejects.toThrow(/image-alt/);
  });

  test("fails on a field without a label", async () => {
    render(<main><h1>Page</h1><input type="text" /></main>);
    await expect(expectAccessible(document.body)).rejects.toThrow(/label/);
  });

  test("passes a labelled field", async () => {
    render(<main><h1>Page</h1><label htmlFor="f">Name</label><input id="f" type="text" /></main>);
    await expectAccessible(document.body);
  });

  test("skips a rule only with its reason", async () => {
    render(<main><h1>Page</h1><img src="data:," /></main>);
    await expect(expectAccessible(document.body, { skip: { "image-alt": "" } })).rejects.toThrow(/reason/);
    await expectAccessible(document.body, { skip: { "image-alt": "a later item draws it with a name" } });
  });
});

test("the page file names its language and has a title (the helper leaves html-has-lang to this test)", () => {
  const html = readFileSync(join(process.cwd(), "index.html"), "utf-8");     // run from frontend/
  expect(html).toMatch(/<html lang="en"/);
  expect(html).toMatch(/<title>[^<]+<\/title>/);
});

const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, { status: 500, body: { detail: "not in this test" } }]));

describe("the screens", () => {
  test("the sign-in card", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByLabelText("Email");
    await expectAccessible(document);   // the title rule too: S7 sets one per view
  });

  test("the Overview", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer(dashboard("t1"));
    render(<App />);
    await screen.findByText(/Couldn't load overview/);
    await expectAccessible(document);   // the title rule too: S7 sets one per view
  });

  test("the Account view", async () => {
    signIn({ role: "org_admin", tenant_id: "t1" });
    fakeServer({ ...dashboard("t1"), "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
                 "GET /api/v1/security": { body: { sessions: [], devices: [], events: [], wrong_passwords: [] } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(accountBlock()).getByRole("button", { name: "Account" }));
    await screen.findByRole("heading", { name: "Two-step sign-in" });
    await expectAccessible(document);   // the title rule too: S7 sets one per view
  });
});
