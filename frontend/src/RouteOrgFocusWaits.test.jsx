// Phase 8, N1914 (the manager's call N1808: build it) - R-9 (a)'s twin of R56-4 = A56-10: an address naming another
// organisation - typed in, or reached by Back - while a super administrator's list of organisations is still read
// waits for the list (R-9 a), but its view's name took the focus at once, while the heading still said
// "Organisations" ("Organisations, heading level 1" heard); the list then opened the organisation under the same
// focused heading, its new words unheard. Now that focus waits for the list, as the sign-in's does (R56-4): the view's
// name once the list has opened the organisation - or "Organisations" at once when the list could not be read (that
// is the view then). With the phone's drawer open, the move closes it and Menu keeps the focus meanwhile - never the
// page body (N1920); a view known at once takes it at once, never via Menu. Only fetch and the window's width are
// replaced; the history is jsdom's.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, sections, signIn } from "./test/server.js";
import { windowAt } from "./test/window.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test" };
const h1 = () => screen.getByRole("heading", { level: 1 });
const menu = () => screen.getByRole("button", { name: "Menu" });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const typed = (hash) => act(async () => { window.location.hash = hash; });
const traverse = (go) => act(async () => {
  const moved = new Promise((resolve) => {
    window.addEventListener("popstate", resolve, { once: true });
    setTimeout(resolve, 300);
  });
  go();
  await moved;
});

beforeEach(() => window.history.pushState(null, "", "/"));
// the owner signed in at `hash`, the list of organisations answered by `organisations`
async function owner(hash, organisations) {
  window.history.replaceState(null, "", `/${hash}`);
  signIn(OWNER);
  fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/review": NOT_HERE,
               "GET /api/v1/organisations": organisations });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("an address's organisation, the list still read: the view's name takes the focus once it says the view "
  + "(N1914)", () => {
  test("an address typed in: no focus while the heading says Organisations - the view's name once the list has "
    + "opened the organisation", async () => {
    const list = deferred();
    await owner("#/overview", () => list.promise);
    await typed("#/trends?org=t2");
    await settle();
    expect(h1()).toHaveTextContent("Organisations");
    expect(h1()).not.toHaveFocus();
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await waitFor(() => expect(h1()).toHaveFocus());
  });

  test("Back to an entry naming it: the same", async () => {
    window.history.replaceState(null, "", "/#/trends?org=t2");
    window.history.pushState(null, "", "/#/overview");
    const list = deferred();
    await owner("#/overview", () => list.promise);
    await traverse(() => window.history.back());
    await settle();
    expect(window.location.hash).toBe("#/trends?org=t2");
    expect(h1()).toHaveTextContent("Organisations");
    expect(h1()).not.toHaveFocus();
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await waitFor(() => expect(h1()).toHaveFocus());
  });

  test("the list could not be read: the view is Organisations - its name takes the focus at once", async () => {
    await owner("#/overview", NOT_HERE);
    await screen.findByRole("button", { name: "Try again" });
    await typed("#/trends?org=t2");
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("Organisations");
  });

  test("a phone, the drawer open: the move closes it and Menu keeps the focus while the list is read - then the "
    + "view's name", async () => {
    windowAt(375);
    const list = deferred();
    const user = await owner("#/overview", () => list.promise);
    await user.click(menu());
    expect(within(sections()).getByRole("link", { name: "Organisations" })).toHaveFocus();
    await typed("#/trends?org=t2");
    await settle();
    expect(menu()).toHaveAttribute("aria-expanded", "false");
    expect(menu()).toHaveFocus();
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await waitFor(() => expect(h1()).toHaveFocus());
  });

  test("... a view that needs no organisation is known at once: its name takes the focus at once, never via Menu",
    async () => {
      windowAt(375);
      const list = deferred();
      const user = await owner("#/overview", () => list.promise);
      await user.click(menu());
      const bounced = vi.spyOn(menu(), "focus");
      await typed("#/review?org=t2");
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(h1()).toHaveTextContent("To review");
      expect(bounced).not.toHaveBeenCalled();
      await act(async () => { list.resolve({ body: LIST }); });
    });
});
