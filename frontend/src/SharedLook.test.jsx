// Phase 8, S10: the shared pieces take Omar's look (panels, buttons, chips, tables, fields, banners, the drawer, the
// sign-in card) - a look, checked by the contrast and reflow tests and in a browser. What behaves: a table row shows
// the pointer only where a click on it does something (a 5b-2 residual: every row had it); and axe on People and the
// employee drawer, with the rules P1 still owes skipped by name.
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

const css = readFileSync(join(process.cwd(), "src", "styles.css"), "utf-8");     // run from frontend/
const rulesFor = (selector) => [...css.matchAll(/(^|\n)([^{}\n/][^{}]*)\{([^}]*)\}/g)]
  .filter((m) => m[2].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[3]).join("\n");

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ROW = (id, name) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 });
const PERSON = { employee_id: "e1", full_name: "Ana Lima", email: "ana.lima@example.test", department: "Finance",
  job_title: "Clerk", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20, campaigns: [] };
// owed by P1 (People by keyboard, labels, the drawer's name) - Phase 8's next items for this page
const OWED_BY_P1 = {
  label: "P1 labels People's search field (React-review LOW)",
  "select-name": "P1 labels People's three filters (React-review LOW)",
  "aria-dialog-name": "P1 names the employee drawer by its heading",
};

async function people() {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
    "GET /api/v1/tenants/t1/dashboard/employees": { body: [ROW("e1", "Ana Lima"), ROW("e2", "Bo Chen")] },
    "GET /api/v1/tenants/t1/dashboard/employees/e1": { body: PERSON },
    "GET /api/v1/tenants/t1/dashboard/employees/e1/trend": { body: { employee_id: "e1", points: [] } },
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("button", { name: "People" }));
  await screen.findByText("Ana Lima");
  return user;
}

describe("a row shows the pointer only where a click does something", () => {
  test("no table row gets the pointer by itself; a row that acts says so", () => {
    expect(rulesFor(".table tbody tr:hover")).not.toMatch(/cursor/);
    expect(rulesFor(".table tbody tr.acts")).toMatch(/cursor:\s*pointer/);
  });

  test("People's rows act (each opens the person's drawer)", async () => {
    await people();
    for (const name of ["Ana Lima", "Bo Chen"]) expect(screen.getByText(name).closest("tr")).toHaveClass("acts");
  });
});

describe("axe", () => {
  test("People", async () => {
    await people();
    await expectAccessible(document, { skip: OWED_BY_P1 });
  });

  test("the employee drawer", async () => {
    const user = await people();
    await user.click(screen.getByText("Ana Lima"));
    await screen.findByRole("heading", { name: "Ana Lima" });
    await expectAccessible(document, { skip: OWED_BY_P1 });
  });
});
