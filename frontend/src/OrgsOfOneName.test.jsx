// Phase 9c, F-c (R11-3, R11's browser run): two organisations of one name could not be told apart where one is chosen -
// "Load sample data" beside the demo organisation makes a second "Northwind Trading Co.". On the AI provider view a
// wrong tick sends the wrong organisation's context to Claude. When a name is shared, and only then, the day each was
// created is said with it, as the Organisations page shows it - and the time too when the day is shared as well. Only
// fetch is replaced. (The times are at noon UTC: one day in every time zone from UTC-11 to UTC+11.)
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import AIProvider from "./components/AIProvider.jsx";
import { orgLabels } from "./orgNames.js";
import { localTime } from "./time.js";
import { GET, ORGS_READ, PUT, ROOT, STATUS } from "./test/aiProvider.js";
import { fakeServer, signIn } from "./test/server.js";

const ORG = (id, name, created_at) => ({ id, name, created_at, users: 1, invited: 0, employees: 9 });
const NW = "Northwind Trading Co.";
const LIST = [ORG("t1", NW, "2026-12-20T12:00:00Z"), ORG("t2", "Contoso", "2026-12-20T12:00:00Z"),
  ORG("t3", NW, "2026-12-22T12:00:00Z")];
const LABELS = [`${NW} - created Dec 20, 2026`, "Contoso", `${NW} - created Dec 22, 2026`];
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const dashboard = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, NOT_HERE]));

beforeEach(() => window.history.pushState(null, "", "/"));

describe("what each is called where one is chosen", () => {
  const labels = (list) => [...orgLabels(list).values()];

  test("its name alone while no other has it", () => {
    expect(labels([LIST[0], LIST[1]])).toEqual([NW, "Contoso"]);
    expect(labels([])).toEqual([]);
  });

  test("a shared name with the day each was created - the others as they were", () => {
    expect(labels(LIST)).toEqual(LABELS);
    expect([...orgLabels(LIST).keys()]).toEqual(["t1", "t2", "t3"]);
  });

  test("of one name and one day: the time too, for those two alone", () => {
    const [noon, one] = ["2026-12-22T12:00:00Z", "2026-12-22T13:05:00Z"];
    expect(labels([LIST[0], ORG("t3", NW, noon), ORG("t4", NW, one), ORG("t5", "Contoso", noon)])).toEqual([
      `${NW} - created Dec 20, 2026`, `${NW} - created Dec 22, 2026, ${localTime(noon)}`,
      `${NW} - created Dec 22, 2026, ${localTime(one)}`, "Contoso"]);
  });

  test("one whose day is not known keeps its name; the other is told apart by its own", () => {
    expect(labels([{ id: "t9", name: NW }, LIST[2], ORG("t8", NW, null)])).toEqual([NW, LABELS[2], NW]);
  });
});

test("the AI provider's ticks: each says which one it is, and the one ticked is the one saved", async () => {
  signIn(ROOT);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ [GET]: { body: { ...STATUS, ticked: [{ id: "t2", name: "Contoso" }] } },
    [ORGS_READ]: { body: LIST }, [PUT]: { body: STATUS } });
  render(<AIProvider />);
  const user = userEvent.setup();
  const list = await screen.findByRole("group", { name: "The organisations allowed to draft with Claude" });
  await waitFor(() => expect(within(list).getAllByRole("checkbox").map((box) => box.labels[0].textContent.trim()))
    .toEqual(LABELS));
  await user.click(within(list).getByRole("checkbox", { name: LABELS[2] }));
  await user.type(screen.getByLabelText("Your code from your authenticator app"), "123456");
  await user.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(server.sent(PUT)).toHaveLength(1));
  expect(server.sent(PUT)[0].json().tenant_ids).toEqual(["t2", "t3"]);
});

describe("the console of a super administrator", () => {
  async function opened() {
    localStorage.setItem("phish_org", "t1");
    signIn(ROOT);
    const server = fakeServer({ [ORGS_READ]: { body: LIST }, ...dashboard("t1"), ...dashboard("t3"),
      "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, "GET /api/v1/tenants/t3/manage/campaigns": { body: [] } });
    render(<App />);
    const picker = await screen.findByRole("combobox", { name: "Organisation" });
    await waitFor(() => expect(picker).toHaveValue("t1"));
    return { server, picker, user: userEvent.setup() };
  }

  test("the top bar's choice, and what is said once one is open", async () => {
    const { server, picker, user } = await opened();
    expect(within(picker).getAllByRole("option").map((o) => o.textContent)).toEqual(["Choose...", ...LABELS]);
    const said = () => document.querySelector('.org-pick [aria-live="polite"]').textContent;
    expect(said()).toBe(`Showing ${LABELS[0]}`);
    await user.selectOptions(picker, LABELS[2]);
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await waitFor(() => expect(server.sent("GET /api/v1/tenants/t3/dashboard/summary")).toHaveLength(1));
    expect(said()).toBe(`Showing ${LABELS[2]}`);                        // of one name, the words would not have changed
  });

  test("the palette's organisations", async () => {
    const { user } = await opened();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(within(await screen.findByRole("dialog", { name: "Search the console" })).getByRole("combobox"),
      "northwind");
    const group = within(screen.getByRole("listbox")).getByRole("group", { name: "Organisations" });
    expect(within(group).getAllByRole("option").map((o) => o.firstChild.textContent)).toEqual([LABELS[0], LABELS[2]]);
  });

  test("the day is the one the Organisations page shows for it", async () => {
    const { user } = await opened();
    await user.click(within(screen.getByRole("navigation", { name: "Pages" })).getByRole("link", { name: "Organisations" }));
    const rows = (await screen.findAllByRole("rowheader")).map((cell) => cell.closest("tr"));
    const at = within(rows[0].closest("table")).getAllByRole("columnheader").findIndex((h) => h.textContent === "Created");
    expect(rows.map((row) => row.children[at].textContent)).toEqual(["Dec 20, 2026", "Dec 20, 2026", "Dec 22, 2026"]);
  });
});
