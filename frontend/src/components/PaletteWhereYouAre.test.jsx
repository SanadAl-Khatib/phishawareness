// Phase 8's fix round, R-6 and R-11 - the command palette's act for where the person already is.
// R-11: "Go to" the view on show ends on its name, as every other "Go to" does. The palette is still open when its act
//   runs - the page behind it inert, so a browser refuses a focus move made then - and its close gives the focus back
//   where the palette was opened from: the move waits for the close's render. (jsdom ignores `inert`: here, as in a
//   browser, nothing inside it takes the focus - as StillThere.test.jsx's, review FX6.)
// R-6: the organisation already open is not opened again - its act is its Overview. A Recompute running for it goes on
//   ("Recomputing..."), its answer refreshes the views; nothing else of the organisation is dropped.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "../App.jsx";
import { deferred, fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = (tid) => `/api/v1/tenants/${tid}/dashboard`;
const reads = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D(tid)}/${p}`, NOT_HERE])), [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
// changed on purpose (A-5): the field is named with the words it shows - found in the palette, which keeps its name
const field = () => within(screen.getByRole("dialog", { name: "Search the console" })).getByRole("combobox");
const h1 = () => screen.getByRole("heading", { level: 1 });

function inertRefusesFocus() {
  const real = HTMLElement.prototype.focus;
  vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function focus(...args) {
    if (this.closest("[inert]")) return undefined;
    return real.apply(this, args);
  });
}

describe("Go to the view on show, from the palette (R-11)", () => {
  test.each([["the Overview", "#/overview", "overview"], ["Trends", "#/trends", "trends"]])(
    "%s: the focus ends on its name, not where the palette was opened from", async (_, address, typed) => {
      inertRefusesFocus();
      window.history.replaceState(null, "", `/${address}`);
      signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
      fakeServer(reads("t1"));
      render(<App />);
      await screen.findByRole("banner");
      const user = userEvent.setup();
      const entries = window.history.length;
      await user.click(screen.getByRole("button", { name: "Search" }));
      await user.type(field(), typed);
      await user.keyboard("{Enter}");
      expect(screen.queryByRole("dialog", { name: "Search the console" })).toBeNull();
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(window.location.hash).toBe(address);
      expect(window.history.length).toBe(entries);                   // no move: no entry
    });
});

describe("the organisation already open, from the palette (R-6)", () => {
  test("its Overview - a Recompute running for it goes on, and its answer refreshes the views", async () => {
    inertRefusesFocus();
    localStorage.setItem("phish_org", "t1");
    window.history.replaceState(null, "", "/#/trends?org=t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    const done = deferred();
    const server = fakeServer({ ...reads("t1"), "GET /api/v1/organisations": { body: [ORG("t1", "Contoso"),
      ORG("t2", "Fabrikam")] }, "POST /api/v1/tenants/t1/recompute": () => done.promise });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Recompute" }));
    expect(screen.getByRole("button", { name: "Recomputing..." })).toBeInTheDocument();
    await user.keyboard("{Control>}k{/Control}");
    await user.type(field(), "contoso");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(screen.getByRole("button", { name: "Recomputing..." })).toBeInTheDocument();   // still running
    const before = server.sent(`GET ${D("t1")}/summary`).length;
    await act(async () => { done.resolve({ body: { recomputed: 3 } }); });
    await waitFor(() => expect(screen.getByRole("button", { name: "Recompute" })).toBeInTheDocument());
    await waitFor(() => expect(server.sent(`GET ${D("t1")}/summary`).length).toBeGreaterThan(before));
  });

  test("on its Overview already: the focus ends on its name, the address and the history unchanged", async () => {
    inertRefusesFocus();
    localStorage.setItem("phish_org", "t1");
    window.history.replaceState(null, "", "/#/overview?org=t1");
    signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
    fakeServer({ ...reads("t1"), "GET /api/v1/organisations": { body: [ORG("t1", "Contoso")] } });
    render(<App />);
    await waitFor(() => expect(window.location.hash).toBe("#/overview?org=t1"));
    await screen.findByRole("button", { name: "Recompute" });
    const user = userEvent.setup();
    const entries = window.history.length;
    await user.click(screen.getByRole("button", { name: "Search" }));
    await user.type(field(), "contoso");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(window.location.hash).toBe("#/overview?org=t1");
    expect(window.history.length).toBe(entries);
  });
});
