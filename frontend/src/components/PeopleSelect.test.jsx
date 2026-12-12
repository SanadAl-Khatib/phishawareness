// Phase 8, F4 (his 1.4): People's rows can be chosen and the chosen exported as a CSV. A box per row ("Select <name>")
// and one over the column for the rows SHOWN - checked when all of them are, mixed when some are; choosing never
// opens the person. From one chosen, a bar: how many, "Export selected", "Clear selection". The export: the columns
// Name, Department, Role, HRS, Band, Susceptibility, Org risk, Campaigns, in the order shown, each cell made safe
// (csv.js), `selected_people.csv`, and a toast (F5). A filter the person changes clears the selection - a toast and
// its Undo say so and put it back; so does "Clear selection" (the focus to the column's box: the bar goes); "Clear
// filters" (F3) clears it too, under its own toast, whose Undo puts both back. The count is said by one polite
// region once the choosing pauses - not at every click. Only fetch and the browser's file hand-over are replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";
import { rulesFor } from "../test/css.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = (id, name, extra = {}) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2, ...extra });
const ROWS = [ROW("e1", "Ana Lima", { hrs: 62, hrs_band: "High" }),
  ROW("e2", "Bo Chen", { department: "IT", seniority_level: "Senior" }),
  ROW("e3", "=HYPERLINK(\"http://evil\",\"Cy\")", { department: "IT, North", hrs: 20, hrs_band: "Low" })];
const CY = ROWS[2].full_name;
const box = (name) => screen.getByRole("checkbox", { name: `Select ${name}` });
const all = () => screen.getByRole("checkbox", { name: "Select all shown" });
const bar = () => document.querySelector(".bulk-bar");
const toastsSaid = () => [...document.querySelectorAll(".toasts .toast")].map((t) => t.firstChild.textContent);

let files;
let saved;
const { createObjectURL, revokeObjectURL } = URL;
beforeEach(() => {
  files = [];
  saved = [];
  URL.createObjectURL = (blob) => { files.push(blob); return `blob:${files.length}`; };
  URL.revokeObjectURL = () => {};
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() { saved.push(this.download); });
});
afterEach(() => {
  URL.createObjectURL = createObjectURL;
  URL.revokeObjectURL = revokeObjectURL;
  vi.restoreAllMocks();
});

async function people(hash = "#/people") {
  window.history.replaceState(null, "", `/${hash}`);
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: ROWS } });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("heading", { level: 2, name: /^All people/ });
  return user;
}

describe("choosing People's rows (F4)", () => {
  test("a box per row and one over the column; choosing never opens the person", async () => {
    const user = await people();
    expect(all()).not.toBeChecked();
    await user.click(box("Bo Chen"));
    expect(box("Bo Chen")).toBeChecked();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(all()).not.toBeChecked();
    expect(all().indeterminate).toBe(true);                                // some of those shown
    await user.click(box("Ana Lima"));
    await user.click(box(CY));
    expect(all()).toBeChecked();
    expect(all().indeterminate).toBe(false);
  });

  test("the column's box chooses the rows shown - only them - and lets them go again", async () => {
    const user = await people("#/people?role=Junior");
    await user.click(all());
    expect(box("Ana Lima")).toBeChecked();
    expect(box(CY)).toBeChecked();
    expect(screen.queryByRole("checkbox", { name: "Select Bo Chen" })).toBeNull();   // not shown, not chosen
    expect(within(bar()).getByText("2 selected")).toBeInTheDocument();
    await user.click(all());
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();   // A-10: the bar keeps its place
  });

  test("the bar from one chosen: how many, Export selected, Clear selection - \"None selected\" at zero (A-10)",
    async () => {
    const user = await people();
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();   // A-10: the bar keeps its place
    await user.click(box("Ana Lima"));
    expect(within(bar()).getByText("1 selected")).toBeInTheDocument();
    expect(within(bar()).getByRole("button", { name: "Export selected" })).toBeInTheDocument();
    expect(within(bar()).getByRole("button", { name: "Clear selection" })).toBeInTheDocument();
  });

  test("the export: the columns, the order shown, each cell safe, CRLF - its file and its toast", async () => {
    const user = await people("#/people?sort=name");
    await user.click(box("Bo Chen"));
    await user.click(box(CY));
    await user.click(within(bar()).getByRole("button", { name: "Export selected" }));
    expect(files).toHaveLength(1);
    expect(files[0].type).toBe("text/csv;charset=utf-8");
    expect(await files[0].text()).toBe(
      "Name,Department,Role,HRS,Band,Susceptibility,Org risk,Campaigns\r\n"
      + '"\'=HYPERLINK(""http://evil"",""Cy"")","IT, North",Junior,20,Low,30,20,2\r\n'
      + "Bo Chen,IT,Senior,40,Moderate,30,20,2\r\n");
    expect(saved).toEqual(["selected_people.csv"]);
    expect(toastsSaid()).toEqual(["Exported 2 selected people."]);
    expect(box("Bo Chen")).toBeChecked();                                  // the selection stays
  });

  test("a filter the person changes clears the selection - a toast, and its Undo puts it back", async () => {
    const user = await people();
    await user.click(box("Ana Lima"));
    await user.click(box("Bo Chen"));
    await user.selectOptions(screen.getByRole("combobox", { name: "Band" }), "Moderate");
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();   // A-10: the bar keeps its place
    expect(toastsSaid()).toEqual(["Selection cleared."]);
    await user.click(within(document.querySelector(".toasts")).getByRole("button", { name: "Undo" }));
    expect(within(bar()).getByText("2 selected")).toBeInTheDocument();
    expect(box("Bo Chen")).toBeChecked();
    expect(toastsSaid()).toEqual([]);
  });

  test("typing a search clears it too - once, not at every letter", async () => {
    const user = await people();
    await user.click(box("Ana Lima"));
    await user.type(screen.getByRole("textbox", { name: "Search by name or job title" }), "bo");
    expect(toastsSaid()).toEqual(["Selection cleared."]);
  });

  test("a sort keeps it", async () => {
    const user = await people();
    await user.click(box("Ana Lima"));
    await user.click(screen.getByRole("button", { name: "Name" }));
    expect(box("Ana Lima")).toBeChecked();
    expect(toastsSaid()).toEqual([]);
  });

  test("Clear selection: the toast and its Undo; the focus to the column's box - the bar says None selected (A-10)",
    async () => {
    const user = await people();
    await user.click(box("Ana Lima"));
    await user.click(within(bar()).getByRole("button", { name: "Clear selection" }));
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();   // A-10: the bar keeps its place
    expect(all()).toHaveFocus();
    expect(toastsSaid()).toEqual(["Selection cleared."]);
    await user.click(within(document.querySelector(".toasts")).getByRole("button", { name: "Undo" }));
    expect(box("Ana Lima")).toBeChecked();
  });

  test("Clear filters clears it under its own toast - whose Undo puts both back", async () => {
    const user = await people("#/people?dept=IT");
    await user.click(box("Bo Chen"));
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(within(bar()).getByText("None selected")).toBeInTheDocument();   // A-10: the bar keeps its place
    expect(toastsSaid()).toEqual(["Filters cleared."]);
    await user.click(within(document.querySelector(".toasts")).getByRole("button", { name: "Undo" }));
    expect(window.location.hash).toBe("#/people?dept=IT");
    expect(box("Bo Chen")).toBeChecked();
  });

  test("the count is said by one polite region once the choosing pauses", async () => {
    const user = await people();
    const region = document.querySelector(".people-count");
    expect(region).toHaveAttribute("aria-live", "polite");
    await new Promise((resolve) => { setTimeout(resolve, 1000); });        // nothing chosen: nothing said, ever
    expect(region).toBeEmptyDOMElement();
    await user.click(box("Ana Lima"));
    await user.click(box("Bo Chen"));
    expect(region).toBeEmptyDOMElement();                                  // not at every click
    await waitFor(() => expect(region).toHaveTextContent("2 selected"), { timeout: 3000 });
    await user.click(box("Bo Chen"));
    await user.click(box("Ana Lima"));
    await waitFor(() => expect(region).toHaveTextContent("None selected"), { timeout: 3000 });
  });

  test("the bar's look", () => {
    expect(rulesFor(".bulk-bar")).toMatch(/display:\s*flex/);
  });
});
