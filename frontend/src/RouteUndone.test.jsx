// Phase 8, the React re-review's R-1 with the manager's call on it: under an open dialog - and under a question, "Still
// there?" or the code to go on - Back, Forward and an address typed in change nothing, and the dialog stays (N1135).
// The address was put back by WRITING the current page's address over the entry the browser had moved to: that entry
// was lost - after the dialog, Back went nowhere, then left the console. Now the move is UNDONE: each entry the console
// writes carries its place in the tab's history, and the browser is sent back - or forward - to the entry on show; no
// entry is written over. An entry with no place (an address typed in: the browser put it after the entry shown) is
// undone by one step back. Only fetch is replaced (the history is the browser's own, jsdom's).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { fakeServer, sections, signIn } from "./test/server.js";
import { noExplanation } from "./test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 40, hrs_band: "Moderate", susceptibility_index: 30, org_risk: 20,
  campaigns_scored: 2 };
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/employees`]: { body: [ROW] },
  [`GET ${D}/employees/e1`]: NOT_HERE, [`GET ${D}/employees/e1/trend`]: NOT_HERE, ...noExplanation("t1", "e1"),
  "GET /api/v1/tenants/t1/manage/campaigns": { body: [] } };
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
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });

beforeEach(() => window.history.pushState(null, "", "/"));
async function console_() {
  window.history.replaceState(null, "", "/#/overview");
  signIn(ANA);
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
  await waitFor(() => expect(window.location.hash).toBe("#/overview"));
  return userEvent.setup();
}

describe("a move under a dialog or a question is undone - no entry is written over (R-1)", () => {
  test("a person's drawer on People, Back: undone; the drawer closed, Back opens the Overview, Forward People",
    async () => {
      const user = await console_();
      await user.click(tab("People"));
      await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
      await screen.findByRole("dialog");
      await back();
      await settle();
      expect(window.location.hash).toBe("#/people");
      expect(screen.getByRole("dialog")).toBeInTheDocument();
      await user.keyboard("{Escape}");
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      await back();
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      expect(window.location.hash).toBe("#/overview");
      await forward();
      await waitFor(() => expect(h1()).toHaveTextContent("People"));
      expect(window.location.hash).toBe("#/people");
    });

  test("the search open, Forward: undone; the search closed, Forward opens what it had reached", async () => {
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
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await forward();
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends");
  });

  test("an address typed in under the search: one step back - and nothing lost: closed, Forward opens it", async () => {
    const user = await console_();
    await user.click(screen.getByRole("button", { name: /^Search/ }));
    await screen.findByRole("dialog", { name: "Search the console" });
    await typed("#/trends");
    await settle();
    expect(window.location.hash).toBe("#/overview");
    expect(h1()).toHaveTextContent("Overview");
    expect(screen.getByRole("dialog", { name: "Search the console" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await forward();
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
  });

  test("the code to go on asked for, Back: undone the same way - once it is over, Back opens the Overview",
    async () => {
      const user = await console_();
      await user.click(tab("Trends"));
      act(() => { window.dispatchEvent(new CustomEvent("phish-confirm-again", { detail: { id: 7, sentence: "" } })); });
      await screen.findByRole("dialog");
      await back();
      await settle();
      expect(window.location.hash).toBe("#/trends");
      expect(h1()).toHaveTextContent("Trends");
      act(() => { window.dispatchEvent(new CustomEvent("phish-confirm-over", { detail: { id: 7 } })); });
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      await back();
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      expect(window.location.hash).toBe("#/overview");
    });

  test("a filter changed replaces the entry - its place kept: back on it later, a Back under the drawer is undone",
    async () => {
        const user = await console_();
        await user.click(tab("People"));
        await user.selectOptions(await screen.findByLabelText("Band"), "Moderate");
        await waitFor(() => expect(window.location.hash).toBe("#/people?band=Moderate"));
        await user.click(tab("Trends"));
        await back();
        await waitFor(() => expect(h1()).toHaveTextContent("People"));
        await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
        await screen.findByRole("dialog");
        await back();
        await settle();
        expect(window.location.hash).toBe("#/people?band=Moderate");
        await user.keyboard("{Escape}");
        await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
        await back();
        await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      });

    test("the undo's own landing moves nothing again: one step, never none (a reload)", async () => {
      const user = await console_();
      await user.click(tab("People"));
      await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
      await screen.findByRole("dialog");
      const go = vi.spyOn(window.history, "go");
      await back();
      await settle();
      await settle();
      expect(go.mock.calls).toEqual([[1]]);
      go.mockRestore();
    });

  test("two Backs under the drawer: both undone - the drawer stays on People", async () => {
    const user = await console_();
    await user.click(tab("Trends"));
    await user.click(tab("People"));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    await screen.findByRole("dialog");
    await back();
    await settle();
    await back();
    await settle();
    expect(window.location.hash).toBe("#/people");
    expect(h1()).toHaveTextContent("People");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await back();
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
  });
});
