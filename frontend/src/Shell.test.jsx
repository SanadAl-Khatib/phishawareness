// Phase 8, S7: the console's shell - the sidebar is the banner (the product, the navigation "Pages", the group
// "Your account"); `main` holds the rest from the top bar on (the view's name - its one h1 -, the actions, "Signed in
// until" (N703)) - so axe finds all content in landmarks. A skip link first in the page moves the focus to the content without touching the address (N709); a
// deliberate move to a view puts the focus on its name - never the first draw (N706); the page's title names the
// view or the signed-out screen, never an organisation (N706, WCAG 2.4.2).
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { expectAccessible } from "./test/axe.js";
import { accountBlock, fakeServer, inMinutes, sections, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = {
  ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
  "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "GET /api/v1/review": NOT_HERE,
  "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
  "GET /api/v1/security": NOT_HERE,
};
// an organisation as the server lists it (OrganisationOut - its counts too: O4b checks the answer's shape)
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
function console_(profile = {}) {
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test", ...profile });
  const server = fakeServer(READS);
  render(<App />);
  return { server, user: userEvent.setup() };
}
const h1 = () => screen.getByRole("heading", { level: 1 });

describe("the shell", () => {
  test("landmarks: the banner holds the navigation and the account group; main holds the view from its name on",
    async () => {
      console_({ signed_in_until: inMinutes(120) });
      const banner = await screen.findByRole("banner");
      expect(screen.getAllByRole("banner")).toHaveLength(1);
      expect(screen.getAllByRole("navigation")).toHaveLength(1);
      expect(screen.getAllByRole("main")).toHaveLength(1);
      expect(screen.queryByRole("complementary")).toBeNull();
      expect(banner).toContainElement(sections());
      expect(banner).toContainElement(accountBlock());
      const main = screen.getByRole("main");
      expect(main).toContainElement(screen.getByRole("heading", { level: 1 }));
      expect(within(main).getByRole("button", { name: "Export" })).toBeInTheDocument();
      expect(within(main).getByText(/^Signed in until/)).toBeInTheDocument();
    });

  test("the skip link is the first Tab stop; it moves the focus to the content and leaves the address alone",
    async () => {
      const { user } = console_();
      await screen.findByRole("banner");
      const before = window.location.href;
      await user.tab();
      const skip = screen.getByRole("link", { name: "Skip to content" });
      expect(skip).toHaveFocus();
      await user.keyboard("{Enter}");
      // the view's name takes the focus - it has a ring and says where the content starts (FR1, RA7 - changed on
      // purpose: it was `main`, whose focus nobody could see)
      expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();
      expect(window.location.href).toBe(before);
    });

  test("the view's name is the page's one h1 and its title; the first draw leaves the focus alone", async () => {
    console_();
    expect(await screen.findByRole("heading", { level: 1, name: "Overview" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(document.title).toBe("Overview - Phishing Risk Console");
    expect(h1()).not.toHaveFocus();
  });

  test.each([["People"], ["Manage"], ["To review"], ["Overview"]])(
    "moving to %s: its name is the h1 and the title, and the focus goes to it", async (name) => {
      const { user } = console_();
      await screen.findByRole("banner");
      if (name === "Overview") await user.click(within(sections()).getByRole("button", { name: "People" }));
      await user.click(within(sections()).getByRole("button", { name }));
      expect(h1()).toHaveTextContent(name);
      expect(h1()).toHaveFocus();
      expect(document.title).toBe(`${name} - Phishing Risk Console`);
    });

  test("Account: its name is the h1 and the focus goes to it", async () => {
    const { user } = console_();
    await screen.findByRole("banner");
    await user.click(within(accountBlock()).getByRole("button", { name: "Account" }));
    expect(h1()).toHaveTextContent("Account");
    expect(h1()).toHaveFocus();
    expect(document.title).toBe("Account - Phishing Risk Console");
  });

  test("opening another organisation puts the focus on the view's name", async () => {
    signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
    localStorage.setItem("phish_org", "t1");
    fakeServer({ ...READS, "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")] },
                 ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
                   (p) => [`GET /api/v1/tenants/t2/dashboard/${p}`, NOT_HERE])) });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByText(/^Contoso - /);
    await user.selectOptions(screen.getByLabelText("Organisation"), "t2");
    await user.click(screen.getByRole("button", { name: "Open organisation" }));
    expect(await screen.findByText(/^Fabrikam - /)).toBeInTheDocument();
    expect(h1()).toHaveFocus();
  });

  test("Signed in until is in the top bar, not in the account group", async () => {
    console_({ signed_in_until: inMinutes(120) });
    await screen.findByRole("banner");
    expect(within(screen.getByRole("main")).getByText(/^Signed in until/)).toBeInTheDocument();
    expect(within(accountBlock()).queryByText(/^Signed in until/)).toBeNull();
  });

  test("the super administrator's organisation is named under the title - never in the page's title", async () => {
    signIn({ role: "super_admin", tenant_id: null, email: "root@example.test" });
    localStorage.setItem("phish_org", "t1");
    fakeServer({ ...READS, "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } });
    render(<App />);
    expect(await screen.findByText(/^Contoso - /)).toBeInTheDocument();
    expect(document.title).toBe("Overview - Phishing Risk Console");
  });

  test("a signed-out screen names the page by its card", async () => {
    fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } } });
    render(<App />);
    await screen.findByLabelText("Email");
    expect(document.title).toBe("Sign in - Phishing Risk Console");
  });

  test("axe finds nothing on the Overview and the Account view - the title rule included", async () => {
    const { user } = console_();
    await screen.findByText(/Couldn't load overview/);
    await expectAccessible(document);
    await user.click(within(accountBlock()).getByRole("button", { name: "Account" }));
    await screen.findByRole("heading", { name: "Two-step sign-in" });
    await expectAccessible(document);
  });
});
