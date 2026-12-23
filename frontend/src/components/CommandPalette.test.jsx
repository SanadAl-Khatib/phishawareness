// Phase 8, F8 (his command palette, on OUR Dialog): Ctrl+K (Cmd+K) or the top bar's Search opens it in a signed-in
// console - pressed again it closes; never over another dialog. One field (a combobox over a listbox, in groups: Go to -
// the views this role may open, Account too; Organisations - a super administrator's, up to 5; People - up to 6, by
// name, department or job title; Campaigns - Manage's roles, up to 5), a case-blind "contains". Arrows move, Enter
// opens, Escape closes; the focus starts in the field and goes back where it was. A view opens as a move does (an
// entry, the focus on its name); an organisation as an Open; a person on People in their drawer; a campaign in Manage's
// Campaigns - refused, with its reason, while the Account view holds the page. People and campaigns are read when it
// opens, never before; a failed read is said in the list. The number of results is said once the typing settles;
// nothing typed is kept. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { media, rulesFor } from "../test/css.js";
import { accountBlock, deferred, fakeServer, signIn } from "../test/server.js";
import { noExplanation } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = (tid) => `/api/v1/tenants/${tid}/dashboard`;
const M = "/api/v1/tenants/t1/manage";
const ROW = (id, name, extra = {}) => ({ employee_id: id, full_name: name, department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2, ...extra });
const ROWS = [ROW("e1", "Ana Lima"), ROW("e2", "Bo Chen", { department: "IT", job_title: "Engineer" }),
  ...["Cy", "Di", "Ed", "Flo", "Gus"].map((n, i) => ROW(`e${i + 3}`, `${n} Test`))];
const CAMPAIGNS = [{ id: "c1", name: "Invoice lure", attack_vector: "credential_harvest", status: "active", tier: 2 }];
const reads = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D(tid)}/${p}`, NOT_HERE]));
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
// changed on purpose (A-5): the field is named with the words it shows - found in the palette, which keeps its name
const field = () => within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox");
const palette = () => screen.queryByRole("dialog", { name: "Search the console" });
const group = (name) => within(screen.getByRole("listbox")).getByRole("group", { name });
const options = (name) => within(group(name)).getAllByRole("option").map((o) => o.firstChild.textContent);
const h1 = () => screen.getByRole("heading", { level: 1 });
const SAVE_FIRST = "Save your new recovery codes first - they are shown only this once. Then choose "
  + "\"I have saved them\".";

async function console_(profile = ANA, routes = {}) {
  window.history.replaceState(null, "", "/");
  signIn(profile);
  const server = fakeServer({ ...reads("t1"), [`GET ${D("t1")}/employees`]: { body: ROWS },
                              [`GET ${M}/campaigns`]: { body: CAMPAIGNS }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the command palette (F8)", () => {
  test("Ctrl+K opens it - and closes it; Cmd+K too; the top bar's Search names its keys", async () => {
    const { user } = await console_();
    await user.keyboard("{Control>}k{/Control}");
    expect(palette()).not.toBeNull();
    expect(field()).toHaveFocus();
    expect(within(palette()).getByRole("heading", { name: "Search the console" })).toHaveClass("sr-only");
    await user.keyboard("{Control>}k{/Control}");
    expect(palette()).toBeNull();
    await user.keyboard("{Meta>}k{/Meta}");
    expect(palette()).not.toBeNull();
    await user.keyboard("{Escape}");
    const search = screen.getByRole("button", { name: "Search" });
    expect(search).toHaveAttribute("aria-keyshortcuts", "Control+K Meta+K");
    await user.click(search);
    expect(palette()).not.toBeNull();
  });

  test("the field is a combobox over its list; the focus goes back where it was", async () => {
    const { user } = await console_();
    const search = screen.getByRole("button", { name: "Search" });
    await user.click(search);
    expect(field()).toHaveAttribute("aria-expanded", "true");
    expect(field()).toHaveAttribute("aria-controls", screen.getByRole("listbox").id);
    await user.keyboard("{Escape}");
    expect(palette()).toBeNull();
    expect(search).toHaveFocus();
  });

  test("Go to: the views this role may open, Account too; a case-blind contains", async () => {
    const { user } = await console_();
    await user.keyboard("{Control>}k{/Control}");
    expect(options("Go to")).toEqual(["Overview", "People", "Trends", "How this score is calculated", "Simulations",
      "Manage", "To review", "Account"]);
    await user.type(field(), "TRE");
    expect(options("Go to")).toEqual(["Trends"]);
  });

  test("a department viewer's Go to has no Manage, no To review", async () => {
    const { user } = await console_({ ...ANA, role: "dept_viewer", department_scope: "Finance" });
    await user.keyboard("{Control>}k{/Control}");
    expect(options("Go to")).toEqual(["Overview", "People", "Trends", "How this score is calculated", "Account"]);
    expect(screen.queryByRole("group", { name: "Campaigns" })).toBeNull();
  });

  test("people and campaigns are read when it opens, never before - up to 6 people, by department or job title too",
    async () => {
      const { server, user } = await console_();
      expect(server.sent(`GET ${D("t1")}/employees`)).toEqual([]);
      await user.keyboard("{Control>}k{/Control}");
      await waitFor(() => expect(options("People")).toHaveLength(6));
      expect(server.sent(`GET ${M}/campaigns`)).toHaveLength(1);
      await user.type(field(), "engineer");
      expect(options("People")).toEqual(["Bo Chen"]);
      await user.clear(field());
      await user.type(field(), "lure");
      expect(options("Campaigns")).toEqual(["Invoice lure"]);
    });

  test("a failed read is said in the list", async () => {
    const { user } = await console_(ANA, { [`GET ${D("t1")}/employees`]:
      { status: 503, body: { detail: "The scores are being recomputed." } } });
    await user.keyboard("{Control>}k{/Control}");
    expect(await within(palette()).findByText("Couldn't load people: The scores are being recomputed."))
      .toBeInTheDocument();
  });

  test("the arrows move the active option, Enter opens it: a view, as a move - an entry, the focus on its name",
    async () => {
      const { user } = await console_();
      await waitFor(() => expect(window.location.hash).toBe("#/overview"));
      const entries = window.history.length;
      await user.keyboard("{Control>}k{/Control}");
      const first = screen.getByRole("option", { name: "Overview" });
      expect(field()).toHaveAttribute("aria-activedescendant", first.id);
      await user.keyboard("{ArrowDown}{ArrowDown}");
      expect(field()).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: "Trends" }).id);
      await user.keyboard("{ArrowUp}");
      expect(screen.getByRole("option", { name: "People" })).toHaveAttribute("aria-selected", "true");
      await user.keyboard("{ArrowDown}{Enter}");
      expect(palette()).toBeNull();
      await user.keyboard("{Control>}k{/Control}");
      await waitFor(() => expect(options("Campaigns")).toEqual(["Invoice lure"]));
      await user.keyboard("{ArrowUp}");                                    // from the first, round to the last
      expect(field()).toHaveAttribute("aria-activedescendant",
        within(group("Campaigns")).getByRole("option").id);
      await user.keyboard("{ArrowDown}");                                  // ... and on to the first again
      expect(field()).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { name: "Overview" }).id);
      await user.keyboard("{Escape}");
      expect(window.location.hash).toBe("#/trends");
      expect(window.history.length).toBe(entries + 1);
      expect(h1()).toHaveTextContent("Trends");
      expect(h1()).toHaveFocus();
    });

  test("a person opens on People, in their drawer", async () => {
    const { user } = await console_(ANA, { [`GET ${D("t1")}/employees/e2`]: NOT_HERE,
                                           [`GET ${D("t1")}/employees/e2/trend`]: NOT_HERE,
                                           ...noExplanation("t1", "e2") });
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    const entries = window.history.length;
    await user.keyboard("{Control>}k{/Control}");
    await user.type(field(), "bo ch");
    await user.click(await screen.findByRole("option", { name: /Bo Chen/ }));
    expect(window.location.hash).toBe("#/people");
    expect(window.history.length).toBe(entries + 1);
    expect(await screen.findByRole("dialog", { name: /Bo Chen/ })).toBeInTheDocument();
  });

  test("a campaign opens Manage's Campaigns", async () => {
    const { user } = await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    const entries = window.history.length;
    await user.keyboard("{Control>}k{/Control}");
    await user.type(field(), "invoice");
    await user.click(await screen.findByRole("option", { name: /Invoice lure/ }));
    expect(window.location.hash).toBe("#/manage");
    expect(window.history.length).toBe(entries + 1);
    expect(within(document.querySelector(".admin-tabs")).getByRole("button", { name: "Campaigns" }))
      .toHaveAttribute("aria-current", "true");
  });

  test("a super administrator's organisations - up to 5; one opens as an Open does", async () => {
    localStorage.setItem("phish_org", "t1");
    const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
    const { user } = await console_({ role: "super_admin", tenant_id: null, email: "owner@example.test" }, {
      ...reads("t2"), "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam"),
        ...["Ga", "Ha", "Ia", "Ja"].map((n, i) => ORG(`t${i + 3}`, `${n} Org`))] } });
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await user.keyboard("{Control>}k{/Control}");
    expect(options("Organisations")).toHaveLength(5);
    await user.type(field(), "fabri");
    await user.click(within(screen.getByRole("listbox")).getByRole("option", { name: "Fabrikam" }));
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t2"));
    expect(h1()).toHaveFocus();
  });

  test("the number of results is said once the typing settles; nothing typed is kept", async () => {
    const { user } = await console_();
    await user.keyboard("{Control>}k{/Control}");
    const region = within(palette()).getByText("", { selector: "[aria-live='polite']" });
    await new Promise((resolve) => { setTimeout(resolve, 800); });            // nothing typed: nothing said
    expect(region).toBeEmptyDOMElement();
    await user.type(field(), "lima");
    expect(region).toBeEmptyDOMElement();                                     // not at every key
    await waitFor(() => expect(region).toHaveTextContent(/^1 result$/), { timeout: 3000 });
    await user.keyboard("{Escape}");
    await user.keyboard("{Control>}k{/Control}");
    expect(field()).toHaveValue("");
    expect(window.location.hash).not.toMatch(/lima/);
    expect(JSON.stringify(localStorage)).not.toMatch(/lima/);
  });

  test("never over another dialog: Ctrl+K inside a person's drawer opens nothing", async () => {
    const { user } = await console_(ANA, { [`GET ${D("t1")}/employees/e1`]: NOT_HERE,
                                           [`GET ${D("t1")}/employees/e1/trend`]: NOT_HERE,
                                           ...noExplanation("t1", "e1") });
    await user.click(within(document.querySelector(".tabs")).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    await screen.findByRole("dialog", { name: /Ana Lima/ });
    await user.keyboard("{Control>}k{/Control}");
    expect(palette()).toBeNull();
  });

  test("refused, with its reason, while the Account view holds the page", async () => {
    const { user } = await console_({ ...ANA, role: "operator" },
      { "POST /api/v1/auth/two-step/recovery-codes": { body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } },
        "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } } });
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
    await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await user.click(screen.getByRole("button", { name: "Make new codes" }));
    await screen.findByText("AAAA-BBBB-CCCC-DDDD");
    await user.keyboard("{Control>}k{/Control}");
    await user.type(field(), "trends");
    await user.keyboard("{Enter}");
    expect(palette()).toBeNull();
    expect(h1()).toHaveTextContent("Account");
    expect(await screen.findByText(SAVE_FIRST)).toHaveAttribute("role", "alert");
  });

  // R-4 (N1135): an address typed in no longer opens another organisation under it - the address is put back; the
  // list read late still opens the organisation the page's own address named, and that closes it
  test("another organisation opened while it is open closes it (the list read late opens the address's); an address "
       + "typed in opens none under it (R-4, N1135)", async () => {
    localStorage.setItem("phish_org", "t1");
    const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
    const list = deferred();
    window.history.replaceState(null, "", "/#/trends?org=t2");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...reads("t1"), ...reads("t2"), [`GET ${D("t2")}/employees`]: { body: [] },
                 "GET /api/v1/tenants/t2/manage/campaigns": { body: [] },
                 "GET /api/v1/organisations": () => list.promise });
    render(<App />);
    await screen.findByRole("banner");
    const user = userEvent.setup();
    await user.keyboard("{Control>}k{/Control}");
    expect(palette()).not.toBeNull();
    await act(async () => { list.resolve({ body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] }); });
    await waitFor(() => expect(screen.getByLabelText("Organisation")).toHaveValue("t2"));
    expect(palette()).toBeNull();
    await user.keyboard("{Control>}k{/Control}");
    expect(palette()).not.toBeNull();
    await act(async () => { window.location.hash = "#/overview?org=t1"; });
    await waitFor(() => expect(window.location.hash).toBe("#/trends?org=t2"));
    expect(screen.getByLabelText("Organisation")).toHaveValue("t2");
    expect(palette()).not.toBeNull();
  });

  test("its look: it fits a 320 px screen; the key hint goes at 460 px and narrower", () => {
    expect(rulesFor(".modal.palette")).toMatch(/width:\s*min\(560px,\s*100%\)/);
    expect(media("(max-width: 460px)")).toMatch(/\.key-hint \{[^}]*display:\s*none/);
  });
});
