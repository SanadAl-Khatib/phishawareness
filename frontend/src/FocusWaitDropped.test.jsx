// Phase 8, the review's R56b-1 (the React review) = A56b-1 (the accessibility review), the manager's call N1819: a focus
// that waits for a super administrator's list of organisations - the sign-in's (R56-4) and an address's (N1914) - was
// given to the view's name when the list came, wherever the focus was then: a person who had pressed Tab meanwhile (the
// skip link, the rail, the top bar) or pressed a control was pulled back to the heading. Now the wait keeps where the
// focus was once the console had drawn the move - the page body after the sign-in, Menu after the phone's drawer closed
// (N1920) - and a focus the person puts anywhere else drops it for good (the house's focusIsStill rule, as R-5's
// inView): the view's name never takes the focus from where they went. The page body is no place chosen. Only fetch
// and the window's width are replaced; the history is jsdom's.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, signIn, signInSteps } from "./test/server.js";
import { windowAt } from "./test/window.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const h1 = () => screen.getByRole("heading", { level: 1 });
const menu = () => screen.getByRole("button", { name: "Menu" });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });
const typed = (hash) => act(async () => { window.location.hash = hash; });
// a press on the page's background: the focus falls to the page body
const toBody = () => act(() => { document.activeElement.blur(); });

beforeEach(() => window.history.pushState(null, "", "/"));

// signed out at `hash`, then the owner's sign-in typed; the list of organisations answered by `list`
async function ownerSignsInAt(hash, list) {
  window.history.replaceState(null, "", `/${hash}`);
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(OWNER), ...OF("t1"),
               "GET /api/v1/organisations": list, "GET /api/v1/review": NOT_HERE,
               "POST /api/v1/auth/logout": { body: { status: "logged_out" } }, "GET /api/v1/auth/two-step": NOT_HERE });
  const page = within(render(<App />).container);
  const user = userEvent.setup({ delay: null });
  await user.type(await page.findByLabelText("Email"), OWNER.email);
  await user.type(page.getByLabelText("Password"), "a long passphrase here");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await user.type(await page.findByLabelText("Code from your authenticator app"), "123456");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("banner");
  await settle();
  return user;
}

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

describe("a focus that waits for the list of organisations is dropped once the person puts the focus elsewhere "
  + "(R56b-1 = A56b-1, N1819)", () => {
  test("the sign-in's: Tab pressed while the list is read - the focus stays where the person put it; the view's "
    + "name does not take it when the list comes", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    const user = await ownerSignsInAt("#/overview", () => held.promise);
    expect(h1()).not.toHaveFocus();
    await user.tab();
    const went = document.activeElement;
    expect(went).not.toBe(document.body);
    await act(async () => { held.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await settle();
    expect(went).toHaveFocus();
  });

  test("... a control pressed meanwhile drops it for good: the focus fallen to the page body after it, the list "
    + "still gives the view's name nothing", async () => {
    localStorage.setItem("phish_org", "t1");
    const held = deferred();
    const user = await ownerSignsInAt("#/overview", () => held.promise);
    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toHaveFocus();
    await toBody();
    await act(async () => { held.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await settle();
    expect(h1()).not.toHaveFocus();
  });

  test("an address's (N1914): typed in while the list is read, then Tab - the focus stays where the person put it",
    async () => {
      const list = deferred();
      const user = await owner("#/overview", () => list.promise);
      await typed("#/trends?org=t2");
      await settle();
      await user.tab();
      const went = document.activeElement;
      expect(went).not.toBe(document.body);
      await act(async () => { list.resolve({ body: LIST }); });
      await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
      await settle();
      expect(went).toHaveFocus();
    });

  test("... on a phone: the drawer the move closes gives Menu the focus - the console's own move, not the person's; "
    + "a Tab from Menu then keeps its place when the list comes", async () => {
    windowAt(375);
    const list = deferred();
    const user = await owner("#/overview", () => list.promise);
    await user.click(menu());
    await typed("#/trends?org=t2");
    await settle();
    expect(menu()).toHaveFocus();
    await user.tab();
    const went = document.activeElement;
    expect(went).toBe(screen.getByRole("button", { name: "Search" }));     // the top bar's, never replaced
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await settle();
    expect(went).toHaveFocus();
  });

  test("... Menu's focus fallen to the page body meanwhile is no place chosen: the view's name takes it when the "
    + "list comes", async () => {
    windowAt(375);
    const list = deferred();
    const user = await owner("#/overview", () => list.promise);
    await user.click(menu());
    await typed("#/trends?org=t2");
    await settle();
    expect(menu()).toHaveFocus();
    await toBody();
    await act(async () => { list.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await waitFor(() => expect(h1()).toHaveFocus());
  });
});
