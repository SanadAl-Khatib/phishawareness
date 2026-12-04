// Phase 8, the React re-review's R-5: a super administrator's list of organisations whose read failed - "Try again"
// puts the focus on the panel's heading and reads it again. When the list that comes opens an organisation - the one
// the address names (R-9 a), or the remembered one - the Organisations view, with the focused heading, is replaced by
// that organisation's page: the focus fell to the page body (WCAG 2.4.3; the house rule "never to the page body"). Now
// it goes to the view's name, as every move's does. A list that opens nothing leaves it on the panel's heading; a focus
// the person took elsewhere meanwhile is left where it is. Only fetch is replaced (the history is jsdom's).
import React from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, test } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ORG = (id, name) => ({ id, name, created_at: null, users: 1, invited: 0, employees: 3 });
const LIST = [ORG("t1", "Contoso"), ORG("t2", "Fabrikam")];
const OF = (tid) => ({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (part) => [`GET /api/v1/tenants/${tid}/dashboard/${part}`, NOT_HERE])),
  [`GET /api/v1/tenants/${tid}/manage/campaigns`]: { body: [] } });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test" };
const h1 = () => screen.getByRole("heading", { level: 1 });
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 50); }); });
const typed = (hash) => act(async () => { window.location.hash = hash; });

beforeEach(() => window.history.pushState(null, "", "/"));
function owner(hash, organisations, remembered) {
  window.history.replaceState(null, "", `/${hash}`);
  if (remembered) localStorage.setItem("phish_org", remembered);
  signIn(OWNER);
  const server = fakeServer({ ...OF("t1"), ...OF("t2"), "GET /api/v1/review": NOT_HERE,
                              "GET /api/v1/organisations": organisations });
  render(<App />);
  return { server, user: userEvent.setup() };
}

describe("\"Try again\" on Organisations never leaves the focus on the page body (R-5)", () => {
  test("the list opens the remembered organisation: the focus on the view's name", async () => {
    const { user } = owner("#/overview", [NOT_HERE, { body: LIST }], "t1");
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await settle();
    expect(h1()).toHaveFocus();
  });

  test("the list opens the address's organisation (R-9 a): the focus on the view's name", async () => {
    const { user } = owner("#/overview", [NOT_HERE, { body: LIST }]);
    await screen.findByRole("button", { name: "Try again" });
    await typed("#/trends?org=t2");
    await settle();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
    await settle();
    expect(h1()).toHaveFocus();
  });

  test("a list that opens nothing: the focus stays on the panel's heading", async () => {
    const { user } = owner("#/overview", [NOT_HERE, { body: LIST }]);
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Try again" })).toBeNull());
    await settle();
    expect(screen.getByRole("heading", { name: "All organisations" })).toHaveFocus();
    expect(h1()).toHaveTextContent("Organisations");
  });

  test("a focus taken elsewhere while the list was read is left where it is", async () => {
    const second = deferred();
    const { user } = owner("#/overview", [NOT_HERE, () => second.promise], "t1");
    await user.click(await screen.findByRole("button", { name: "Try again" }));
    const search = screen.getByRole("button", { name: /^Search/ });
    search.focus();
    await act(async () => { second.resolve({ body: LIST }); });
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await settle();
    expect(search).toHaveFocus();
  });
});
