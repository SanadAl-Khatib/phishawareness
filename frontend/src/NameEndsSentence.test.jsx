// Phase 8, the fourth browser look's B4-2. "dv.finance@preview.test is invited to Northwind Trading Co.. Choose a
// password to accept." - two full stops where an organisation's name ends with one. A sentence that ends with a name
// takes no second full stop: the invitation, the address's organisation that is not on the list ("- showing <name>."),
// a person removed from the roster ("Removed <name>." - a name such as "... Jr."). Names that end otherwise keep the
// full stop. Only fetch (and the roster's confirm) is replaced.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import ManageRoster from "./components/ManageRoster.jsx";
import { ended } from "./sentence.js";
import { fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const INSPECT = "POST /api/v1/account/link/inspect";
const TOKEN = "Abc_def-0123456789abcdefghijklmnopqrstuvwxy";
const INVITE = (organisation) => ({ purpose: "invite", email: "dv.finance@preview.test", organisation,
                                    expires_at: "2026-10-01T09:30:00Z" });
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const OF = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE]));
const M = "/api/v1/tenants/t1/manage";
const PERSON = (id, full_name) => ({ id, full_name, email: `${id}@example.test`, department: "Finance",
  job_title: "Clerk", seniority_level: "Junior", active: true });

describe("a sentence that ends with a name takes no second full stop (B4-2)", () => {
  test.each([
    ["Northwind Trading Co.", "Northwind Trading Co."],
    ["Contoso", "Contoso."],
    ["Fabrikam Inc. (EU)", "Fabrikam Inc. (EU)."],
  ])("ended(%j) is %j", (text, said) => {
    expect(ended(text)).toBe(said);
  });

  test.each([
    ["Northwind Trading Co.",
     "dv.finance@preview.test is invited to Northwind Trading Co. Choose a password to accept."],
    ["Contoso", "dv.finance@preview.test is invited to Contoso. Choose a password to accept."],
  ])("the invitation to %j", async (organisation, said) => {
    fakeServer({ [INSPECT]: { body: INVITE(organisation) } });
    render(<App initialLink={TOKEN} />);
    await screen.findByRole("heading", { name: "Accept your invitation" });
    expect(document.body.textContent).toContain(said);
    expect(document.body.textContent).not.toContain("..");
  });

  test("the address's organisation not on the list - showing one whose name ends with a full stop", async () => {
    window.history.replaceState(null, "", "/#/people?org=t9");
    localStorage.setItem("phish_org", "t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...OF("t1"), "GET /api/v1/organisations": { body: [ORG("t1", "Contoso Ltd."), ORG("t2", "Fabrikam")] },
                 [`GET ${M}/campaigns`]: { body: [] } });
    render(<App />);
    // the banner's own words (its Dismiss button apart), exactly
    expect(await screen.findByText("The organisation in the address is not on your list - showing Contoso Ltd.",
                                   { selector: ".main .banner" })).toBeInTheDocument();
  });

  test("a person removed whose name ends with a full stop", async () => {
    vi.stubGlobal("confirm", () => true);
    fakeServer({ [`GET ${M}/employees`]: [{ body: [PERSON("e1", "Sam Rivers Jr.")] }, { body: [] }],
                 [`DELETE ${M}/employees/e1`]: { status: 204 } });
    render(<main><ManageRoster tenantId="t1" /></main>);
    const user = userEvent.setup();
    await user.click(within((await screen.findByText("Sam Rivers Jr.")).closest("tr"))
      .getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("Removed Sam Rivers Jr.")).toBeInTheDocument();
  });
});
