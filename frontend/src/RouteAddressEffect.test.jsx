// Phase 8's fix round, R-10: the address follows what is shown - and writes only when that changed. A browser changes
// the address first and says so (hashchange) in a later task: a render of the console in between (a session-watch
// answer, an organisations read, a network refused) wrote the OLD address over the new one, and the Back or the
// address typed in was lost without a word. An address that is no route ("#x", or none at all after Back to the page's
// first entry) is the console's own again at once - once it knows it (a super administrator's list read) - never an
// account link's (the one listener takes the link out of the address first, and the link's page shows). Only fetch is
// replaced (the history is jsdom's).
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, sections, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const READS = { ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET ${D}/${p}`, NOT_HERE])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
  "POST /api/v1/account/link/inspect": { body: { purpose: "invite", email: "new.person@example.test",
                                                 organisation: "Contoso", expires_at: "2026-10-01T09:30:00Z" } } };
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const h1 = () => screen.getByRole("heading", { level: 1 });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });
const traverse = (go) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  go();
  await moved;
});

beforeEach(() => window.history.pushState(null, "", "/"));
async function console_() {
  window.history.replaceState(null, "", "/#/overview");
  signIn(ANA);
  fakeServer(READS);
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("the address is written only when what is shown changed (R-10)", () => {
  test("a render between the address's change and its hashchange leaves the new address alone - it opens", async () => {
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    act(() => {
      window.location.hash = "#/trends";                  // changed now; its hashchange comes in a later task
      window.dispatchEvent(new CustomEvent("phish-outside-country", { detail: { sentence: "Not from here." } }));
    });                                                    // ... and the console rendered for another reason meanwhile
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    expect(window.location.hash).toBe("#/trends");
  });

  test("an address typed in that is no route is the console's own again, at once", async () => {
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    await act(async () => { window.location.hash = "#x"; });
    await settle();
    expect(window.location.hash).toBe("#/overview");
    expect(h1()).toHaveTextContent("Overview");
  });

  test("Back to an entry with no #part is the console's own again - the view stays", async () => {
    const user = await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    window.history.pushState(null, "", "/");               // an entry with no #part (no event)
    await user.click(within(sections()).getByRole("link", { name: "Trends" }));
    expect(window.location.hash).toBe("#/trends");
    await traverse(() => window.history.back());
    await settle();
    expect(window.location.hash).toBe("#/trends");
    expect(h1()).toHaveTextContent("Trends");
  });

  test("... but not before a super administrator's list is read: the view is not known yet - written once it is",
    async () => {
      const list = deferred();
      window.history.replaceState(null, "", "/#/people?org=t1");
      localStorage.setItem("phish_org", "t1");
      signIn({ role: "super_admin", tenant_id: null, email: "owner@example.test" });
      fakeServer({ ...READS, "GET /api/v1/organisations": () => list.promise });
      render(<App />);
      await screen.findByRole("banner");
      await act(async () => { window.location.hash = "#x"; });
      await settle();
      expect(window.location.hash).toBe("#x");                           // never "#/organisations" meanwhile
      await act(async () => {
        list.resolve({ body: [{ id: "t1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }] });
      });
      await waitFor(() => expect(window.location.hash).toBe("#/people?org=t1"));
      expect(h1()).toHaveTextContent("People");
    });

  test("an account link pasted over the console is its page - and no route is written over the address", async () => {
    await console_();
    await waitFor(() => expect(window.location.hash).toBe("#/overview"));
    await act(async () => { window.location.hash = "#link=violet-harbor-ceramic-47"; });
    expect(await screen.findByLabelText("New password")).toBeInTheDocument();
    await settle();
    expect(window.location.hash).toBe("");
  });
});
