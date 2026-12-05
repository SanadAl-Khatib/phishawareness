// Phase 8, the fourth browser look's B4-9. Every move to a view puts the focus on its name (the h1 - N706) - but a
// sign-in did not: its form, and the button pressed, went with the console's first draw, and the focus fell to the
// page body (seen at three sign-ins: a department viewer twice, the owner at an address naming an organisation). A
// sign-in is the person's own move: the view it opens takes the focus on its name, as any other move - the address's
// view too, and kept when the organisation the address names opens with the list. A page opened already signed in is
// no move: nothing takes the focus on its first draw (N706). Only fetch is replaced (src/test/server.js).
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { fakeServer, signIn, signInSteps } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const reads = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, NOT_HERE]));
const h1 = () => screen.getByRole("heading", { level: 1 });
const ANA = { role: "org_admin", tenant_id: "t1", email: "ana@example.test", department_scope: null };
const DI = { role: "dept_viewer", tenant_id: "t1", email: "di@example.test", department_scope: "Finance" };
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const ORGS = [{ id: "o1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }];

// signed out at `hash`, then the sign-in typed: the password, then the code
async function signInAt(hash, profile, routes = {}) {
  window.history.replaceState(null, "", `/${hash}`);
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(profile), ...reads("t1"),
               ...routes });
  const page = within(render(<App />).container);
  const user = userEvent.setup({ delay: null });
  await user.type(await page.findByLabelText("Email"), profile.email);
  await user.type(page.getByLabelText("Password"), "a long passphrase here");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await user.type(await page.findByLabelText("Code from your authenticator app"), "123456");
  await user.click(page.getByRole("button", { name: "Sign in" }));
  await screen.findByRole("banner");
}

describe("after a sign-in the view's name has the focus (B4-9)", () => {
  test("an administrator: the Overview's name - not the page body", async () => {
    await signInAt("#/overview", ANA);
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("Overview");
  });

  test("a department viewer: the same", async () => {
    await signInAt("#/overview", DI);
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("Overview");
  });

  test("the view the address names - its name", async () => {
    await signInAt("#/people", ANA);
    await waitFor(() => expect(h1()).toHaveFocus());
    expect(h1()).toHaveTextContent("People");
  });

  test("an address naming an organisation: kept on the view's name once the list has opened it", async () => {
    await signInAt("#/overview?org=o1", OWNER, { "GET /api/v1/organisations": { body: ORGS }, ...reads("o1") });
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Organisation" })).toHaveValue("o1"));
    expect(h1()).toHaveFocus();
  });
});

describe("a page opened already signed in is no move (N706)", () => {
  test("nothing takes the focus on its first draw", async () => {
    window.history.replaceState(null, "", "/#/overview");
    signIn(ANA);
    fakeServer(reads("t1"));
    render(<App />);
    await screen.findByRole("banner");
    await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
    expect(h1()).not.toHaveFocus();
    expect(document.activeElement).toBe(document.body);
  });
});
