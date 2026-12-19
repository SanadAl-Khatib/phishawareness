// Phase 8's fix round, R-4 with the manager's call N1135: while any dialog is open - a person's drawer, the command
// palette, a view's own ("Mark as reviewed?", "Forget this device", "Reset two-step") - Back, Forward and an address
// typed in do not change the view: the address is put back, as over a question ("Still there?", the code to go on).
// The dialog stays, with what was typed in it; nothing behind it moves. Once it is closed, the address is followed
// again. Only fetch is replaced (and the history is the browser's own, jsdom's).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, sections, signIn } from "./test/server.js";
import { noExplanation } from "./test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 };
const ENTRY = { id: "r1", account: "bo@example.test", role: "operator", organisation: "Contoso", kind: "copied_device",
  high: true, app: "console", browser: "Firefox", network: "203.0.113.0/24", at: "2026-10-28T08:15:00Z", count: 1,
  reviewed_at: null, reviewed_by: null, note: null };
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: [ROW] },
  [`GET ${D}/employees/e1`]: NOT_HERE, [`GET ${D}/employees/e1/trend`]: NOT_HERE, ...noExplanation("t1", "e1"),
  "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, "GET /api/v1/review": { body: { entries: [ENTRY] } } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const h1 = () => screen.getByRole("heading", { level: 1 });
const tab = (name) => within(sections()).getByRole("link", { name });
const traverse = (go) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  go();
  await moved;
});
const back = () => traverse(() => window.history.back());
const forward = () => traverse(() => window.history.forward());
const typed = (hash) => act(async () => { window.location.hash = hash; });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });

beforeEach(() => window.history.pushState(null, "", "/"));
async function console_() {
  window.history.replaceState(null, "", "/#/overview");
  signIn(ANA);
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("no view changes under an open dialog (R-4, N1135)", () => {
  test("a person's drawer open on People: Back is put back - People stays, the drawer with it", async () => {
    const user = await console_();
    await user.click(tab("People"));
    expect(window.location.hash).toBe("#/people");
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const drawer = await screen.findByRole("dialog");
    await back();
    await settle();
    expect(window.location.hash).toBe("#/people");
    expect(h1()).toHaveTextContent("People");
    expect(screen.getByRole("dialog")).toBe(drawer);
  });

  test("the command palette open: an address typed in is put back - the view stays, the palette open", async () => {
    const user = await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    const palette = await screen.findByRole("dialog", { name: "Search the console" });
    await typed("#/trends");
    await settle();
    expect(window.location.hash).toBe("#/overview");
    expect(h1()).toHaveTextContent("Overview");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBe(palette);
  });

  test("... and Forward too", async () => {
    const user = await console_();
    await user.click(tab("Trends"));
    await back();
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    await screen.findByRole("dialog", { name: "Search the console" });
    await forward();
    await settle();
    expect(window.location.hash).toBe("#/overview");
    expect(h1()).toHaveTextContent("Overview");
  });

  test("a view's own dialog, with a note typed in it: Back is put back - the dialog stays, with the note", async () => {
    const user = await console_();
    await user.click(tab("To review"));
    await user.click(await screen.findByRole("button", { name: "Mark reviewed" }));
    const dialog = await screen.findByRole("dialog", { name: "Mark as reviewed?" });
    await user.type(within(dialog).getByRole("textbox"), "Asked him");
    await back();
    await settle();
    expect(window.location.hash).toBe("#/review");
    expect(h1()).toHaveTextContent("To review");
    expect(within(screen.getByRole("dialog", { name: "Mark as reviewed?" })).getByRole("textbox"))
      .toHaveValue("Asked him");
  });

  test("once the dialog is closed, an address is followed again", async () => {
    const user = await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    await screen.findByRole("dialog", { name: "Search the console" });
    await typed("#/trends");
    await settle();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    await typed("#/trends");
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(h1()).toHaveFocus();
  });

  test("the administrators' guide says so", () => {
    const doc = readFileSync(join(process.cwd(), "..", "docs", "Administration.md"), "utf-8").replace(/\s+/g, " ");
    expect(doc).toContain("While a dialog is open - a person's details, the search (Ctrl+K), a question the console "
      + "asks - Back, Forward and an address typed in change nothing: the address is put back, and the dialog stays as "
      + "it is. Close it first.");
  });
});
