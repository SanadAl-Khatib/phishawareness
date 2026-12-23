// Phase 8's fix round, C-2 = R-1 (the code and React reviews of chat 53), with the manager's call N1130: a person
// chosen in the command palette while People is on show opens their drawer and changes nothing of the list - its
// filters, its sort, its saved view (F3), its search text, its chosen rows, its address and its history entry. From
// another view a person opens People as before (a new entry, on its saved view - F3), their drawer open. Only fetch
// is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, signIn } from "../test/server.js";
import { noExplanation } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = (id, name, extra = {}) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2, ...extra });
const ROWS = [ROW("e1", "Ana Lima"), ROW("e2", "Bo Chen", { department: "IT", job_title: "Engineer" }),
  ROW("e3", "Bea Stone", { department: "IT", job_title: "Engineer" })];
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const KEY = "phish_people_view_t1";
// changed on purpose (A-5): the field is named with the words it shows - found in the palette, which keeps its name
const field = () => within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox");

async function console_(hash) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(ANA);
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: ROWS },
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    [`GET ${D}/employees/e2`]: NOT_HERE, [`GET ${D}/employees/e2/trend`]: NOT_HERE,
    ...noExplanation("t1", "e2") });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}
async function choosePerson(user, typed, name) {
  await user.keyboard("{Control>}k{/Control}");
  await user.type(field(), typed);
  await user.click(await screen.findByRole("option", { name }));
  return screen.findByRole("dialog", { name });
}

describe("a person chosen in the palette (C-2 = R-1, N1130)", () => {
  test("People on show: their drawer opens, and nothing of the list changes - filters, sort, saved view, search, "
    + "the chosen rows, the address, the history", async () => {
    const user = await console_("#/people?dept=IT&sort=name");
    await screen.findByRole("button", { name: "Bo Chen" });
    await waitFor(() => expect(JSON.parse(localStorage.getItem(KEY))).toEqual({ dept: "IT", sort: "name" }));
    await user.type(screen.getByLabelText("Search by name or job title"), "b");
    await user.click(screen.getByRole("checkbox", { name: "Select Bea Stone" }));
    const entries = window.history.length;
    await choosePerson(user, "bo ch", /Bo Chen/);
    expect(window.location.hash).toBe("#/people?dept=IT&sort=name");
    expect(window.history.length).toBe(entries);
    expect(JSON.parse(localStorage.getItem(KEY))).toEqual({ dept: "IT", sort: "name" });
    expect(screen.getByLabelText("Department")).toHaveValue("IT");
    expect(screen.getByRole("heading", { level: 2, name: /sorted by Name/ })).toBeInTheDocument();
    expect(screen.getByLabelText("Search by name or job title")).toHaveValue("b");
    expect(screen.getByRole("checkbox", { name: "Select Bea Stone" })).toBeChecked();
  });

  test("from another view: People opens on its saved view - a new entry - their drawer open", async () => {
    localStorage.setItem(KEY, JSON.stringify({ dept: "IT" }));
    const user = await console_("#/overview");
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    const entries = window.history.length;
    await choosePerson(user, "bo ch", /Bo Chen/);
    await waitFor(() => expect(screen.getByLabelText("Department")).toHaveValue("IT"));
    expect(window.location.hash).toBe("#/people?dept=IT");
    expect(window.history.length).toBe(entries + 1);
    expect(JSON.parse(localStorage.getItem(KEY))).toEqual({ dept: "IT" });
  });
});
