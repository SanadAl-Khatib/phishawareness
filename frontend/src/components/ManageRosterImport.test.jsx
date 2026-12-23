// Chat 75, H-4 (N3844): of the refused rows the server names (at most 50) the Employees tab said three and nothing of
// the others. It says how many more there are now, and a line under the message opens to all that the server named.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { announced, fakeServer } from "../test/server.js";
import ManageRoster from "./ManageRoster.jsx";

const M = "/api/v1/tenants/t1/manage";
const ANA = { id: "e1", full_name: "Ana Lima", email: "ana@example.test", department: "Sales", job_title: "Clerk",
              seniority_level: null, active: true };
const wrong = (n) => Array.from({ length: n }, (_, i) => `row ${i + 2}: email: not an address`);

async function imported(skipped, errors, more = {}) {
  fakeServer({ [`GET ${M}/employees`]: { body: [ANA] },
               [`POST ${M}/employees/import`]: { body: { created: 2, updated: 0, skipped, errors } }, ...more });
  render(<main><ManageRoster tenantId="t1" /></main>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: /Import CSV/ }));
  await user.upload(screen.getByLabelText("CSV file of employees"),
                    new File(["full_name,email\n"], "people.csv", { type: "text/csv" }));
  await user.click(screen.getByRole("button", { name: "Import" }));
  await announced("status", `Imported: 2 created, 0 updated, ${skipped} skipped.`);
  return user;
}

test("45 skipped rows: three in the message, 42 more, and all 45 a click away", async () => {
  const user = await imported(45, wrong(45));
  expect(screen.getByRole("status")).toHaveTextContent("Imported: 2 created, 0 updated, 45 skipped. First issues: "
    + "row 2: email: not an address; row 3: email: not an address; row 4: email: not an address; and 42 more.");
  const line = screen.getByText("All 45 skipped rows");
  const list = line.closest("details");
  expect(list).not.toHaveAttribute("open");
  expect(screen.getByRole("status")).not.toContainElement(list);      // the list is not read out with the message
  await user.click(line);
  expect(list).toHaveAttribute("open");
  expect(within(list).getAllByRole("listitem").map((item) => item.textContent)).toEqual(wrong(45));
});

test("more skipped rows than the server names: it says so", async () => {
  await imported(123, wrong(50));
  expect(screen.getByRole("status")).toHaveTextContent("; and 120 more.");
  expect(within(screen.getByText("The first 50 of 123 skipped rows").closest("details"))
    .getAllByRole("listitem", { hidden: true })).toHaveLength(50);
});

test("three skipped rows are all in the message, and no list is offered", async () => {
  await imported(3, wrong(3));
  expect(screen.getByRole("status").textContent).toMatch(/row 4: email: not an address$/);
  expect(document.querySelector("details")).toBeNull();
});

test("the list goes with its message", async () => {
  vi.spyOn(window, "confirm").mockReturnValue(true);
  const user = await imported(45, wrong(45), { [`PATCH ${M}/employees/e1`]: { body: { ...ANA, active: false } } });
  await user.click(screen.getByRole("button", { name: "Mark departed: Ana Lima" }));
  await announced("status", "Ana Lima marked as departed.");
  expect(document.querySelector("details")).toBeNull();
});
