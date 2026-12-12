// Phase 8's fix round, A-10 (a mis-click; my call N1353): People's selection bar keeps its place. It was inserted above
// the rows at the first box ticked and taken out at the last one unticked - every row moved by its height under the
// pointer, so the next box clicked was the row just ticked. The bar is drawn while nobody is chosen too - "None
// selected", its buttons not usable yet - the same element at every count: nothing above the rows comes or goes.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = (id, name) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 });
const box = (name) => screen.getByRole("checkbox", { name: `Select ${name}` });
const bar = () => document.querySelector(".bulk-bar");

async function people() {
  window.history.replaceState(null, "", "/#/people");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: [ROW("e1", "Ana Lima"),
    ROW("e2", "Bo Chen")] } });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("heading", { level: 2, name: /^All people/ });
  return user;
}

describe("People's selection bar keeps its place (A-10)", () => {
  test("nobody chosen: the bar is there - None selected, its buttons not usable yet", async () => {
    await people();
    expect(bar()).not.toBeNull();
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();
    expect(within(bar()).getByRole("button", { name: "Export selected" })).toBeDisabled();
    expect(within(bar()).getByRole("button", { name: "Clear selection" })).toBeDisabled();
  });

  test("the first box ticked and the last unticked: the same bar, nothing above the rows comes or goes", async () => {
    const user = await people();
    const before = bar();
    const table = document.querySelector("table");
    expect(before.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await user.click(box("Ana Lima"));
    expect(bar()).toBe(before);
    expect(within(bar()).getByText("1 selected")).toBeInTheDocument();
    expect(within(bar()).getByRole("button", { name: "Export selected" })).toBeEnabled();
    expect(within(bar()).getByRole("button", { name: "Clear selection" })).toBeEnabled();
    await user.click(box("Ana Lima"));
    expect(bar()).toBe(before);
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();
  });
});
