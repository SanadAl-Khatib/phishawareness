// Phase 8, O3 - the console's final accessibility pass: its keyboard paths, walked with the keyboard alone (Tab,
// Shift+Tab, Enter, Escape, the arrows, Ctrl+K - user-event): a sign-in from the page's first focus; every view of the
// role reached from the navigation, each landing on its name; Manage's tabs; the phone's drawer; the palette; Campaign
// alerts; a dialog in and out, the focus back where it was. Each feature's own keyboard rules have their own tests
// (Drawer, Dialog, the palette's, the bell's, People's...): here are the paths a keyboard user walks through the
// whole console, end to end. Only fetch and the window's width (matchMedia) are replaced.
// Each path is one long walk of the whole app, a hundred keys and more: a second or two on a PC at rest, but past the
// runner's own 5 s when other suites have every core (three builders saw it, chat 71). So a limit of their own (LIMIT)
// - only the clock's: what each path must reach is asked as before.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { accountBlock, fakeServer, sections, signIn, signInSteps } from "./test/server.js";
import { windowAt } from "./test/window.js";

const LIMIT = 20_000;
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const M = "/api/v1/tenants/t1/manage";
const ADMIN = { role: "org_admin", tenant_id: "t1", email: "admin@example.test", department_scope: null };
const CAMPAIGN = (id, name, submitted) => ({ campaign_id: id, name, vector: "credential_harvest", tier: 2,
  targets: 10, mean_depth: 1, opened: 5, clicked: 3, submitted, reported: 0, seen: 0, department: null });
const READS = {
  ...Object.fromEntries(["summary", "departments", "trend", "employees"].map((p) => [`GET ${D}/${p}`, NOT_HERE])),
  [`GET ${D}/campaigns`]: { body: [CAMPAIGN("c1", "Invoice lure", 2)] },
  [`POST ${D}/campaigns/seen`]: { body: { status: "seen" } },
  [`GET ${M}/campaigns`]: { body: [] },
  [`GET ${M}/employees`]: { body: [] },
  [`GET ${M}/users`]: { body: [] },
  "GET /api/v1/review": { body: { entries: [{ id: "r1", account: "ana@example.test", role: "operator",
    organisation: "Contoso", kind: "copied_device", high: true, app: "console", browser: "Firefox",
    network: "203.0.113.0/24", at: "2026-11-18T08:15:00Z", count: 1, reviewed_at: null, reviewed_by: null,
    note: null, country: null, allowances: [] }] } },
  "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } },
};
const h1 = () => screen.getByRole("heading", { level: 1 });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });

// Tab - or Shift+Tab - until `target` has the focus: the keyboard's way there, never a click
async function tabTo(user, target, { back = false, most = 120 } = {}) {
  for (let i = 0; i < most; i += 1) {
    if (document.activeElement === target) return;
    await user.keyboard(back ? "{Shift>}{Tab}{/Shift}" : "{Tab}");
  }
  throw new Error(`not reached by ${back ? "Shift+Tab" : "Tab"}: ${target.outerHTML.slice(0, 120)}`);
}
// from the page's top, as a person starts again: nothing focused, then Tab
async function fromTheTop(user, target) {
  act(() => { document.activeElement?.blur(); });
  await tabTo(user, target);
}

async function console_(routes = {}, hash = "#/overview") {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(ADMIN);
  document.cookie = "pa_csrf=csrf-1; path=/";
  const server = fakeServer({ ...READS, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return { server, user: userEvent.setup() };
}

describe("the console by keyboard alone (O3)", { timeout: LIMIT }, () => {
  test("a sign-in from the page's first focus: the address, the password, the code - then the Overview's name",
    async () => {
      window.history.replaceState(null, "", "/#/overview");
      fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(ADMIN), ...READS });
      render(<App />);
      const user = userEvent.setup();
      const email = await screen.findByLabelText("Email");
      await tabTo(user, email);
      await user.keyboard("admin@example.test");
      await tabTo(user, screen.getByLabelText("Password"));
      await user.keyboard("a long passphrase here{Enter}");
      const code = await screen.findByLabelText("Code from your authenticator app");
      await tabTo(user, code);
      await user.keyboard("123456{Enter}");
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(h1()).toHaveTextContent("Overview");
    });

  test("every view of an administrator from the navigation: Tab to its link, Enter - its name has the focus",
    async () => {
      const { user } = await console_();
      const views = [["Overview", sections], ["People", sections], ["Trends", sections], ["Manage", sections],
                     ["To review", sections], ["Account", accountBlock]];
      for (const [name, where] of views) {
        await fromTheTop(user, within(where()).getByRole("link", { name }));
        await user.keyboard("{Enter}");
        await waitFor(() => expect(h1()).toHaveTextContent(name));
        await waitFor(() => expect(h1()).toHaveFocus());
      }
    });

  test("Manage's tabs: Tab to each, Enter - it is the one open", async () => {
    const { user } = await console_({}, "#/manage");
    await screen.findByRole("heading", { level: 1, name: "Manage" });
    for (const tab of ["Employees", "Users", "Campaigns"]) {
      const button = within(screen.getByRole("main")).getByRole("button", { name: tab });
      await fromTheTop(user, button);
      await user.keyboard("{Enter}");
      await waitFor(() => expect(button).toHaveAttribute("aria-current", "true"));
      expect(button).toHaveFocus();
    }
  });

  test("the phone's drawer: Menu by Enter, a section by Enter - the drawer closes, the view's name has the focus",
    async () => {
      windowAt(375);
      const { user } = await console_();
      await fromTheTop(user, screen.getByRole("button", { name: "Menu" }));
      await user.keyboard("{Enter}");
      expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "true");
      await tabTo(user, within(sections()).getByRole("link", { name: "Trends" }));
      await user.keyboard("{Enter}");
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-expanded", "false");
    });

  test("the palette: Ctrl+K, a few letters, Enter - the view opened, its name focused; Escape leaves all as it was",
    async () => {
      const { user } = await console_();
      await user.keyboard("{Control>}k{/Control}");
      const field = within(await screen.findByRole("dialog", { name: "Search the console" })).getByRole("combobox");
      expect(field).toHaveFocus();
      await user.keyboard("Trends{Enter}");
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      await waitFor(() => expect(h1()).toHaveFocus());
      await user.keyboard("{Control>}k{/Control}");
      await screen.findByRole("dialog", { name: "Search the console" });
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("dialog", { name: "Search the console" })).toBeNull();
      expect(h1()).toHaveFocus();
      expect(h1()).toHaveTextContent("Trends");
    });

  test("Campaign alerts: Tab to the bell, Enter opens them, Tab reaches an entry, Escape - back on the bell",
    async () => {
      const { user } = await console_();
      const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
      await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
      await fromTheTop(user, bell());
      await user.keyboard("{Enter}");
      const region = await screen.findByRole("region", { name: "Campaign alerts" });
      await tabTo(user, within(region).getByRole("button", { name: "Invoice lure: 2 submitted, 0 reported" }));
      await user.keyboard("{Escape}");
      expect(screen.queryByRole("region", { name: "Campaign alerts" })).toBeNull();
      expect(bell()).toHaveFocus();
    });

  test("a dialog: Mark reviewed by Enter - the focus in it, Tab stays in it, Escape - back on its button", async () => {
    const { user } = await console_({}, "#/review");
    const mark = await screen.findByRole("button", { name: "Mark reviewed" });
    await fromTheTop(user, mark);
    await user.keyboard("{Enter}");
    const dialog = await screen.findByRole("dialog", { name: "Mark as reviewed?" });
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));
    for (let i = 0; i < 6; i += 1) {
      await user.keyboard("{Tab}");
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
    await user.keyboard("{Escape}");
    await settle();
    expect(screen.queryByRole("dialog", { name: "Mark as reviewed?" })).toBeNull();
    expect(mark).toHaveFocus();
  });
});
