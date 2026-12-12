// Phase 8, FR1 (the accessibility review's RA4, Level A): Manage's add forms - every label tied to its field, the
// CSV file field named; axe runs on each form open (the before-audit saw them closed).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import { expectAccessible } from "../test/axe.js";
import { fakeServer } from "../test/server.js";
import ManageCampaigns from "./ManageCampaigns.jsx";
import ManageRoster from "./ManageRoster.jsx";

const M = "/api/v1/tenants/t1/manage";
const LONE_LABEL = /<label>(?:(?!<\/label>)[\s\S])*<\/label>\s*<(input|select)\b/;

describe("Manage's add forms: every label tied to its field", () => {
  test.each(["ManageCampaigns.jsx", "ManageRoster.jsx", "ManageSettings.jsx"])("%s: no label stands alone", (file) => {
    expect(readFileSync(join(process.cwd(), "src", "components", file), "utf-8")).not.toMatch(LONE_LABEL);
  });

  test("a new campaign's fields by their names - and axe on the form open", async () => {
    fakeServer({ [`GET ${M}/campaigns`]: { body: [] } });
    const { container } = render(<main><ManageCampaigns tenantId="t1" /></main>);
    await userEvent.setup().click(await screen.findByRole("button", { name: "+ New campaign" }));
    for (const name of ["Name", "GoPhish campaign id (optional)"]) {
      expect(screen.getByRole("textbox", { name })).toBeInTheDocument();
    }
    for (const name of ["Tier", "Attack vector"]) expect(screen.getByRole("combobox", { name })).toBeInTheDocument();
    await expectAccessible(container);
  });

  test("a new employee's fields and the CSV file by their names - and axe on both forms open", async () => {
    fakeServer({ [`GET ${M}/employees`]: { body: [] } });
    const { container } = render(<main><ManageRoster tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "+ Add employee" }));
    for (const name of ["Full name", "Email", "Department", "Job title", "Manager email (optional)"]) {
      expect(screen.getByRole("textbox", { name })).toBeInTheDocument();
    }
    expect(screen.getByRole("combobox", { name: "Seniority (optional)" })).toBeInTheDocument();
    await expectAccessible(container);
    await user.click(screen.getByRole("button", { name: /Import CSV/ }));
    expect(screen.getByLabelText("CSV file of employees")).toHaveAttribute("type", "file");
    await expectAccessible(container);
  });
});
