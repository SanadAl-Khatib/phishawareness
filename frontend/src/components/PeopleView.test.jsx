// Phase 8, F3 (his 1.3): People's view is saved per organisation on this browser - `phish_people_view_<organisation>`:
// its department, band and role filters and its sort; NEVER its search text (G9: a name or an email may be in it).
// People opened with no setting in its address opens on the saved view (and the address follows); an address that
// names any of People's settings is shown as it is - a shared link is never mixed with an older saved view (his
// "the address wins per field" left the fields it does not name to the saved view). A saved view is read field by
// field, its types too; storage that throws is a page that forgets. A note says the view is saved; "Clear filters"
// clears the filters and the search text - the sort stays - with a toast and its Undo (F5). A sign-out takes the
// saved views away on this browser. Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { rulesFor } from "../test/css.js";
import { setSession } from "../api.js";
import { accountBlock, fakeServer, sections, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = (tid) => `/api/v1/tenants/${tid}/dashboard`;
const ROW = (id, name, extra = {}) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2, ...extra });
const ROWS = [ROW("e1", "Ana Lima", { hrs: 62, hrs_band: "High" }),
  ROW("e2", "Bo Chen", { department: "IT", seniority_level: "Senior" }),
  ROW("e3", "Cy Diaz", { department: "IT", hrs: 20, hrs_band: "Low" })];
const reads = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D(tid)}/${p}`, NOT_HERE])), [`GET ${D(tid)}/employees`]: { body: ROWS } });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const KEY = "phish_people_view_t1";
const stored = (key = KEY) => JSON.parse(localStorage.getItem(key));
const select = (name) => screen.getByRole("combobox", { name });
const names = () => screen.getAllByRole("button", { name: /^(Ana Lima|Bo Chen|Cy Diaz)$/ }).map((b) => b.textContent);
const drawn = () => screen.findByRole("heading", { level: 2, name: /^All people/ });
const at = (hash) => window.history.replaceState(null, "", `/${hash}`);
async function console_(hash = "", extra = {}) {
  if (hash) at(hash);
  signIn(ANA);
  fakeServer({ ...reads("t1"), "POST /api/v1/auth/logout": { status: 204 },
               "GET /api/v1/setup/status": { body: { needed: false } }, ...extra });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}
const people = async (user) => user.click(await within(sections()).findByRole("link", { name: "People" }));

afterEach(() => { vi.restoreAllMocks(); });

describe("People's saved view (F3)", () => {
  test("a filter or a sort chosen is saved for this organisation - the search text never", async () => {
    const user = await console_("#/people");
    await drawn();
    await user.selectOptions(select("Band"), "High");
    await user.click(screen.getByRole("button", { name: "Name" }));
    expect(stored()).toEqual({ band: "High", sort: "name" });
    await user.type(screen.getByRole("textbox", { name: "Search by name or job title" }), "ana.lima@example.test");
    expect(localStorage.getItem(KEY)).not.toMatch(/ana/);
    await user.selectOptions(select("Band"), "All bands");
    await user.click(screen.getByRole("button", { name: "HRS" }));
    expect(localStorage.getItem(KEY)).toBeNull();                        // the first look: nothing left to keep
  });

  test("People opened by its section opens on the saved view - the address follows, in place", async () => {
    localStorage.setItem(KEY, JSON.stringify({ dept: "IT", sort: "name" }));
    const user = await console_();
    await people(user);
    await drawn();
    expect(select("Department")).toHaveValue("IT");
    expect(names()).toEqual(["Bo Chen", "Cy Diaz"]);
    expect(window.location.hash).toBe("#/people?dept=IT&sort=name");
    expect(screen.getByText("Saved view")).toBeInTheDocument();
  });

  test("an address that names any of People's settings is shown as it is - never mixed with the saved view",
    async () => {
      localStorage.setItem(KEY, JSON.stringify({ dept: "IT", sort: "name" }));
      await console_("#/people?band=High");
      await drawn();
      expect(select("Department")).toHaveValue("");
      expect(select("Band")).toHaveValue("High");
      expect(names()).toEqual(["Ana Lima"]);
      expect(window.location.hash).toBe("#/people?band=High");
      expect(stored()).toEqual({ band: "High" });                          // what is shown is the view kept
    });

  test("a saved view is read field by field, its types too - and one that is no view at all is none", async () => {
    localStorage.setItem(KEY, JSON.stringify({ dept: { name: "IT" }, band: "Purple", role: "Senior", sort: "name",
                                               dir: "sideways", q: "ana" }));
    await console_("#/people");
    await drawn();
    expect(select("Role")).toHaveValue("Senior");
    expect(select("Department")).toHaveValue("");
    expect(select("Band")).toHaveValue("");
    expect(screen.getByRole("textbox", { name: "Search by name or job title" })).toHaveValue("");
    expect(window.location.hash).toBe("#/people?role=Senior&sort=name");
    expect(names()).toEqual(["Bo Chen"]);                                 // no "Purple" band, no "sideways"
  });

  test.each(["not json", "null", "[\"band\"]", "\"High\"", "{\"dept\":\"a@b.test\"}"])(
    "a saved view of another kind is none: %s", async (junk) => {
      localStorage.setItem(KEY, junk);
      await console_("#/people");
      await drawn();
      expect(window.location.hash).toBe("#/people");
      expect(names()).toEqual(["Ana Lima", "Bo Chen", "Cy Diaz"]);
    });

  test("storage that throws is a page that forgets: People works, and says nothing is saved", async () => {
    const { getItem, setItem } = Storage.prototype;                       // the rest of the console's storage works
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(function get(key) {
      if (key.startsWith("phish_people_view_")) throw new Error("storage is off");
      return getItem.call(this, key);
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function set(key, value) {
      if (key.startsWith("phish_people_view_")) throw new Error("storage is off");
      return setItem.call(this, key, value);
    });
    const user = await console_("#/people");
    await drawn();
    await user.selectOptions(select("Band"), "High");
    expect(names()).toEqual(["Ana Lima"]);
    expect(screen.queryByText("Saved view")).toBeNull();
  });

  test("each organisation has its own", async () => {
    localStorage.setItem("phish_org", "t1");
    localStorage.setItem("phish_people_view_t2", JSON.stringify({ band: "Low" }));
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
    fakeServer({ ...reads("t1"), ...reads("t2"),
                 "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] } });
    render(<App />);
    const user = userEvent.setup();
    await people(user);
    await drawn();
    expect(select("Band")).toHaveValue("");
    await user.selectOptions(screen.getByLabelText("Organisation"), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    await people(user);
    await drawn();
    expect(select("Band")).toHaveValue("Low");
    expect(window.location.hash).toBe("#/people?org=t2&band=Low");
  });

  test("the note says the view is saved - for this organisation, on this browser", async () => {
    const user = await console_("#/people");
    await drawn();
    expect(screen.queryByText("Saved view")).toBeNull();
    await user.selectOptions(select("Band"), "High");
    const note = screen.getByText("Saved view");
    expect(note.closest(".view-note")).toHaveTextContent("Saved view - kept for this organisation on this browser");
  });

  test("Clear filters: the filters and the search text go, the sort stays; a toast says so, and Undo puts them back",
    async () => {
      const user = await console_("#/people?dept=IT&band=Low&sort=name");
      await drawn();
      const search = screen.getByRole("textbox", { name: "Search by name or job title" });
      await user.type(search, "cy");
      expect(names()).toEqual(["Cy Diaz"]);
      await user.click(screen.getByRole("button", { name: "Clear filters" }));
      expect(window.location.hash).toBe("#/people?sort=name");
      expect(search).toHaveValue("");
      expect(search).toHaveFocus();                                     // the button went with the filters
      expect(names()).toEqual(["Ana Lima", "Bo Chen", "Cy Diaz"]);
      expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
      const toast = document.querySelector(".toasts .toast");
      expect(toast).toHaveTextContent("Filters cleared.");
      await user.click(within(toast).getByRole("button", { name: "Undo" }));
      expect(window.location.hash).toBe("#/people?dept=IT&band=Low&sort=name");
      expect(search).toHaveValue("cy");
      expect(names()).toEqual(["Cy Diaz"]);
      expect(stored()).toEqual({ dept: "IT", band: "Low", sort: "name" });
    });

  // F5b: from the search field, where Clear filters leaves the focus, F8 reaches the toast's Undo (Ctrl+Z there is the
  // field's own); Enter puts the filters back, and the focus returns to the field
  test("after Clear filters, F8 reaches its Undo from the search field - and the focus comes back to it", async () => {
    const user = await console_("#/people?band=Low");
    await drawn();
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    const search = screen.getByRole("textbox", { name: "Search by name or job title" });
    expect(search).toHaveFocus();
    await user.keyboard("{F8}");
    expect(within(document.querySelector(".toasts")).getByRole("button", { name: "Undo" })).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(window.location.hash).toBe("#/people?band=Low");
    expect(search).toHaveFocus();
  });

  test("no filter set, no Clear filters", async () => {
    await console_("#/people?sort=name");
    await drawn();
    expect(screen.queryByRole("button", { name: "Clear filters" })).toBeNull();
    expect(screen.getByText("Saved view")).toBeInTheDocument();          // the sort is kept too
  });

  test("a sign-out takes the saved views away on this browser - and nothing else", async () => {
    localStorage.setItem("phish_people_view_t2", JSON.stringify({ band: "Low" }));
    localStorage.setItem("phish_console_theme", "light");
    const user = await console_("#/people");
    await drawn();
    await user.selectOptions(select("Band"), "High");
    expect(stored()).toEqual({ band: "High" });
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await screen.findByLabelText("Email");
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(localStorage.getItem("phish_people_view_t2")).toBeNull();
    expect(localStorage.getItem("phish_console_theme")).toBe("light");
  });

  test("the note's look: quiet, on one line", () => {
    expect(rulesFor(".view-note")).toMatch(/white-space:\s*nowrap/);
    expect(rulesFor(".view-note")).toMatch(/color:\s*var\(--text-faint\)/);
  });

  // F3b (the manager's finding on de0de5a): wherever the console drops what it keeps of an account, the saved views go
  // too - not only at a sign-out made here: a session the server ended (an idle end, a sign-out in another tab), and
  // another account's sign-in at this browser. The same account signing in again keeps them.
  test("a session the server ends - an idle end, a sign-out elsewhere - takes the saved views away", async () => {
    const user = await console_("#/people", { [`GET ${D("t1")}/trend`]:
      { status: 401, body: { detail: "You were signed out after 30 minutes without use.", code: "idle" } } });
    await drawn();
    await user.selectOptions(select("Band"), "High");
    expect(stored()).toEqual({ band: "High" });
    await user.click(within(sections()).getByRole("link", { name: "Trends" }));
    await waitFor(() => expect(screen.queryByRole("navigation", { name: "Pages" })).toBeNull());   // signed out
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  test("another account signing in at this browser takes them away; the same account keeps them", () => {
    setSession(ANA);
    localStorage.setItem(KEY, JSON.stringify({ band: "High" }));
    setSession({ ...ANA, email: "ANA@example.test", department_scope: "Finance" });     // the same account
    expect(stored()).toEqual({ band: "High" });
    setSession({ ...ANA, email: "bo@example.test" });                                   // another one
    expect(localStorage.getItem(KEY)).toBeNull();
    localStorage.setItem(KEY, JSON.stringify({ band: "Low" }));
    setSession(null);                                                                   // dropped
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  test("a sign-out the server cannot take yet keeps them - the session goes on", async () => {
    localStorage.setItem("phish_people_view_t2", JSON.stringify({ band: "Low" }));
    const user = await console_("#/people", { "POST /api/v1/auth/logout":
      { status: 503, body: { detail: "busy" }, headers: { "Retry-After": "120" } } });
    await drawn();
    await user.selectOptions(select("Band"), "High");
    await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(document.querySelector(".main .banner")).not.toBeNull());
    expect(stored()).toEqual({ band: "High" });
    expect(stored("phish_people_view_t2")).toEqual({ band: "Low" });     // another organisation's too
  });
});

