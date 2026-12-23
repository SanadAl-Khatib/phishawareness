// Phase 8, P1: People by keyboard - a person opens from a real button in the name cell; a column sorts from a button
// in its header, which says how it is sorted; the search field and the filters have labels - and the person's
// drawer is a real dialog: named by its heading, the focus in it, the page behind it out of reach, Tab kept inside,
// Escape or a click beside it closes it and the focus goes back to the button that opened it (the audit's section
// 4). The list's and the person's answers are checked for what they draw from (K2's rule): another shape is a
// failed read, said in the page's own words.
import React from "react";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";
import { noExplanation } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read
import People from "./People.jsx";

const EMPLOYEES = "GET /api/v1/tenants/t1/dashboard/employees";
const PERSON_READ = "GET /api/v1/tenants/t1/dashboard/employees/e1";
const TREND_READ = "GET /api/v1/tenants/t1/dashboard/employees/e1/trend";
const NOT_PROPER = "The server did not answer properly (200) - try again in a moment.";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ROW = (id, name, extra = {}) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2, ...extra });
const ROWS = [ROW("e1", "Ana Lima", { hrs: 62, hrs_band: "High" }),
  ROW("e2", "Bo Chen", { department: "IT", seniority_level: "Senior" })];
const CAMPAIGN = { campaign_id: "c1", campaign_name: "Invoice lure", tier: 2, vector: "credential_harvest",
  compromise_depth: 3, campaign_risk_severity: 41, campaign_risk_susceptibility: 30, penetration_ratio: 0.5,
  reported: false, breached: true, reasons: ["clicked the link"] };
const PERSON = { employee_id: "e1", full_name: "Ana Lima", email: "ana.lima@example.test", department: "Finance",
  job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20,
  summary: "", campaigns: [CAMPAIGN] };
const TREND = { employee_id: "e1", points: [{ date: "2026-11-01", hrs: 50 }, { date: "2026-11-08", hrs: 62 }] };

// R1d: drawn alone - no address to keep them - its filters and sort are its own (in the console, App keeps them)
test("drawn alone, People keeps its own choices", async () => {
  fakeServer({ [EMPLOYEES]: { body: ROWS } });
  render(<main><People tenantId="t1" refreshKey={0} onSelect={() => {}} /></main>);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Name" }));
  expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("All people - sorted by Name (ascending)");
  await user.selectOptions(screen.getByRole("combobox", { name: "Band" }), "High");
  expect(screen.getAllByRole("button", { name: /^(Ana Lima|Bo Chen)$/ }).map((b) => b.textContent))
    .toEqual(["Ana Lima"]);
});

async function people(routes = {}, { drawn = true } = {}) {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
    [EMPLOYEES]: { body: ROWS }, [PERSON_READ]: { body: PERSON }, [TREND_READ]: { body: TREND }, ...noExplanation("t1", "e1"), ...routes,
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("link", { name: "People" }));
  if (drawn) await screen.findByRole("button", { name: "Ana Lima" });
  return user;
}
const person = (name) => screen.getByRole("button", { name });
async function opened(user, name = "Ana Lima") {
  await user.click(person(name));
  return screen.findByRole("dialog", { name });
}

describe("People by keyboard", () => {
  test("a person opens from a real button in the name cell - by keyboard", async () => {
    const user = await people();
    expect(person("Ana Lima")).toHaveAttribute("aria-haspopup", "dialog");
    expect(person("Ana Lima").closest("td")).not.toBeNull();
    person("Ana Lima").focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("dialog", { name: "Ana Lima" })).toBeInTheDocument();
  });

  test("each column sorts from a button in its header; the header says how it is sorted", async () => {
    const user = await people();
    const header = (name) => screen.getByRole("columnheader", { name });
    const names = () => screen.getAllByRole("button", { name: /^(Ana Lima|Bo Chen)$/ }).map((b) => b.textContent);
    expect(header("HRS")).toHaveAttribute("aria-sort", "descending");
    expect(header("Name")).toHaveAttribute("aria-sort", "none");
    within(header("Name")).getByRole("button", { name: "Name" }).focus();
    await user.keyboard("{Enter}");
    expect(header("Name")).toHaveAttribute("aria-sort", "ascending");
    expect(header("HRS")).toHaveAttribute("aria-sort", "none");
    expect(names()).toEqual(["Ana Lima", "Bo Chen"]);
    await user.keyboard(" ");
    expect(header("Name")).toHaveAttribute("aria-sort", "descending");
    expect(names()).toEqual(["Bo Chen", "Ana Lima"]);
    // the triangle beside the name says nothing a screen reader has not heard from aria-sort
    for (const mark of document.querySelectorAll(".sort-mark")) expect(mark).toHaveAttribute("aria-hidden", "true");
  });

  test("the search field and the three filters have labels", async () => {
    await people();
    expect(screen.getByRole("textbox", { name: "Search by name or job title" })).toBeInTheDocument();
    for (const name of ["Department", "Role", "Band"]) expect(screen.getByRole("combobox", { name })).toBeInTheDocument();
  });

  test("a click elsewhere on the row opens the person too - the focus comes back to the row's button", async () => {
    const user = await people();
    const row = person("Ana Lima").closest("tr");
    await user.click(within(row).getByText("62"));
    await screen.findByRole("dialog", { name: "Ana Lima" });
    await user.keyboard("{Escape}");
    expect(within(row).getByRole("button", { name: "Ana Lima" })).toHaveFocus();
  });
});

// FR1 (RA6): "No matching people." appears as typing filters the table - a status a screen reader is told
test("no person matches: a status region says so", async () => {
  const user = await people();
  const status = screen.getByRole("status");
  expect(status).toHaveTextContent("");
  await user.type(screen.getByRole("textbox", { name: "Search by name or job title" }), "zzz");
  expect(status).toHaveTextContent("No matching people.");
});

describe("the person's drawer is a real dialog", () => {
  test("named by its heading, the focus on its Close button, the page behind it inert, Tab kept inside", async () => {
    const user = await people();
    const dialog = await opened(user);
    expect(dialog).toHaveAttribute("aria-modal", "true");
    const close = within(dialog).getByRole("button", { name: "Close" });
    expect(close).toHaveFocus();
    for (const behind of [document.querySelector("header"), document.querySelector("main")]) {
      expect(behind).toHaveAttribute("inert");
    }
    await user.tab();
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(close).toHaveFocus();
    expect(await within(dialog).findByText("Invoice lure")).toBeInTheDocument();
  });

  test("Escape closes it, and the focus goes back to the person's button", async () => {
    const user = await people();
    await opened(user);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(person("Ana Lima")).toHaveFocus();
    expect(document.querySelector("main")).not.toHaveAttribute("inert");
  });

  test("a click beside it closes it; a click in it does not", async () => {
    const user = await people();
    const dialog = await opened(user);
    await user.click(within(dialog).getByRole("heading", { name: "Ana Lima" }));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.click(dialog.parentElement);                                 // the scrim beside the drawer
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(person("Ana Lima")).toHaveFocus();
  });

  // FR1 (the React review's RR6): a press that starts in the panel - selecting text by dragging - and ends beside it
  // is no click on the scrim; one that starts and ends on the scrim is. The other way round too (Phase 8, X7): a
  // press that starts beside it and ends in it - the browser gives that click to the scrim, the parent of both.
  // Changed on purpose (X7): the press that closes it ends with a pointer-up on the scrim, as a real one does.
  test("a press that starts in it and ends beside it - or the other way round - leaves it open", async () => {
    const user = await people();
    const dialog = await opened(user);
    const scrim = dialog.parentElement;
    const heading = within(dialog).getByRole("heading", { name: "Ana Lima" });
    fireEvent.pointerDown(heading);
    fireEvent.pointerUp(scrim);
    fireEvent.click(scrim);
    expect(screen.getByRole("dialog", { name: "Ana Lima" })).toBeInTheDocument();
    fireEvent.pointerDown(scrim);
    fireEvent.pointerUp(heading);
    fireEvent.click(scrim);
    expect(screen.getByRole("dialog", { name: "Ana Lima" })).toBeInTheDocument();
    fireEvent.pointerDown(scrim);
    fireEvent.pointerUp(scrim);
    fireEvent.click(scrim);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  test("its Close button closes it - the focus back on the person's button", async () => {
    const user = await people();
    const dialog = await opened(user);
    await user.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(person("Ana Lima")).toHaveFocus();
  });
});

describe("the answers are checked for what is drawn from them (K2's rule)", () => {
  test.each([
    ["not a list", { people: "two" }],
    ["a row null", [ROWS[0], null]],
    ["a name an object", [ROW("e1", { first: "Ana" })]],
    ["a band that is none of the four", [ROW("e1", "Ana Lima", { hrs_band: "Severe" })]],
    ["a score a text", [ROW("e1", "Ana Lima", { hrs: "40" })]],
    ["a job title an object", [ROW("e1", "Ana Lima", { job_title: {} })]],
    ["a role a number", [ROW("e1", "Ana Lima", { seniority_level: 3 })]],
  ])("an employee list of another shape is a failed read: %s", async (_, body) => {
    await people({ [EMPLOYEES]: { body } }, { drawn: false });
    expect(await screen.findByText(`Couldn't load people: ${NOT_PROPER}`)).toBeInTheDocument();
  });

  test.each([
    ["no list of campaigns", { ...PERSON, campaigns: "none" }],
    ["a campaign's vector missing", { ...PERSON, campaigns: [{ ...CAMPAIGN, vector: undefined }] }],
    ["a campaign's reasons no list", { ...PERSON, campaigns: [{ ...CAMPAIGN, reasons: "clicked" }] }],
    ["a campaign's flag a number", { ...PERSON, campaigns: [{ ...CAMPAIGN, reported: 0 }] }],
    ["the band none of the four", { ...PERSON, hrs_band: "Severe" }],
    ["the summary an object", { ...PERSON, summary: {} }],
  ])("a person's answer of another shape: the drawer says it could not load - still named, still closable: %s",
    async (_, body) => {
      const user = await people({ [PERSON_READ]: { body } });
      const dialog = await opened(user);
      expect(await within(dialog).findByText(`Couldn't load: ${NOT_PROPER}`)).toBeInTheDocument();
      await user.click(within(dialog).getByRole("button", { name: "Close" }));
      expect(screen.queryByRole("dialog")).toBeNull();
    });

  test.each([
    ["of another shape", { body: { employee_id: "e1", points: [{ date: "2026-11-01", hrs: "50" }] } }, NOT_PROPER],
    ["that fails", { status: 500, body: { detail: "The server is busy - try again in a moment." } },
      "The server is busy - try again in a moment."],
  ])("a person's trend %s: the drawer says so where the trend would be - the rest is drawn", async (_, answer, why) => {
    const user = await people({ [TREND_READ]: answer });
    const dialog = await opened(user);
    expect(await within(dialog).findByText(`Couldn't load trend: ${why}`)).toBeInTheDocument();
    expect(within(dialog).getByText("Invoice lure")).toBeInTheDocument();
  });

  test("a list read left behind says nothing when it fails late", async () => {
    const late = deferred();
    fakeServer({ [EMPLOYEES]: [() => late.promise, { body: ROWS }] });
    const { rerender } = render(<People tenantId="t1" refreshKey={0} onSelect={() => {}} />);
    rerender(<People tenantId="t1" refreshKey={1} onSelect={() => {}} />);
    expect(await screen.findByRole("button", { name: "Ana Lima" })).toBeInTheDocument();
    late.resolve({ status: 500, body: { detail: "The first read failed." } });
    await act(() => new Promise((resolve) => { setTimeout(resolve, 100); }));
    expect(screen.queryByText(/Couldn't load people/)).toBeNull();
  });
});
