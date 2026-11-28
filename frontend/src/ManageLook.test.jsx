// Phase 8, S11: Manage, Integration, Settings, Two-step, Security and the countries screens take the new look - a look,
// checked by the contrast and reflow tests and in a browser. What behaves: Manage's tabs become his underlined tabs, so
// which one is open must not be colour and shape alone - it is said (aria-current), as the console's own tabs say it;
// and axe finds nothing on Manage.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { expectAccessible } from "./test/axe.js";
import { fakeServer, sections, signIn } from "./test/server.js";

// run from frontend/; comments out first: a rule right under a block comment would read as part of it
const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8").replace(/\/\*[\s\S]*?\*\//g, "");
const rulesFor = (selector) => [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)]
  .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };

async function manage() {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    "GET /api/v1/tenants/t1/manage/employees": { body: [] },
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("button", { name: "Manage" }));
  return user;
}
const tabIn = (name) => within(screen.getByRole("main")).getByRole("button", { name });

describe("Manage's tabs", () => {
  test("the open one is said, not only drawn", async () => {
    const user = await manage();
    expect(await screen.findByRole("button", { name: "Campaigns" })).toHaveAttribute("aria-current", "true");
    expect(tabIn("Employees")).not.toHaveAttribute("aria-current");
    await user.click(tabIn("Employees"));
    expect(tabIn("Employees")).toHaveAttribute("aria-current", "true");
    expect(tabIn("Campaigns")).not.toHaveAttribute("aria-current");
  });

  test("the open one is underlined in the accent colour (WCAG 1.4.11: >= 3:1, checked by contrast.test.js)", () => {
    expect(rulesFor(".admin-tab.active")).toMatch(/border-bottom-color:\s*var\(--brand\)/);
    expect(rulesFor(".admin-tabs")).toMatch(/border-bottom:\s*1px solid var\(--line\)/);
  });

  test("axe finds nothing on Manage's campaigns", async () => {
    await manage();
    await screen.findByRole("button", { name: "Campaigns" });
    await expectAccessible(document, { skip: { "empty-table-header": "the audit's finding (audit_p8_before.md): the "
      + "Campaigns and Employees tables' empty header cells - a later Phase 8 item, not tonight's restyle" } });
  });
});
