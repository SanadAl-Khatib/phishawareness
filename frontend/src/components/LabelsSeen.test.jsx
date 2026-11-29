// Phase 8, RA10 + RA11 (the accessibility review): a field's name is what the person sees.
// RA10 (WCAG 3.3.2): the GoPhish control's "Group name", "Department (blank = everyone)" and "Campaign name" had a
//   label for screen readers only - to the eye a box saying "All Staff", or nothing once typed in. Each now has a
//   label that is seen, as the fields under them have.
// RA11 (2.5.3): People's search was named "Search by name or job title" while it showed "Search name / title...":
//   one wording for both, so a name spoken to voice control is the one on screen.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, sections, signIn } from "../test/server.js";
import GoPhishControlPanel from "./integration/GoPhishControlPanel.jsx";

describe("the GoPhish control's three fields have labels that are seen (RA10)", () => {
  test.each(["Group name", "Department (blank = everyone)", "Campaign name"])("%s", async (name) => {
    render(<GoPhishControlPanel tenantId="t1" role="org_admin" />);
    const field = screen.getByRole("textbox", { name });
    const [label] = field.labels;
    expect(label).toHaveTextContent(name);
    expect(label).not.toHaveClass("sr-only");
    expect(label).toHaveClass("int-label");                       // as the fields under them
    await userEvent.setup().type(field, "Finance");
    expect(label).toBeVisible();                                   // still there once typed in
    expect(field).not.toHaveAttribute("placeholder", name);        // the name is the label's, not a placeholder's
  });
});

describe("People's search says on screen what it is named (RA11)", () => {
  test("its placeholder is its name's words", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
    fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
      "GET /api/v1/tenants/t1/dashboard/employees": { body: [] } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("button", { name: "People" }));
    const search = await screen.findByRole("textbox", { name: "Search by name or job title" });
    expect(search).toHaveAttribute("placeholder", "Search by name or job title");
  });
});
