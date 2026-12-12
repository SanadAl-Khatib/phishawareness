// Phase 8, the small re-review's R56-4 (the React review) = A56-10 (the accessibility review): B4-9 gives the view's name
// the focus after a sign-in - but a super administrator's first draw has no list of organisations yet, so the heading
// said "Organisations" when it took the focus ("Organisations, heading level 1" heard); the list then opened the
// remembered organisation (or the address's) under the same focused heading, now "Overview" - a focused element's new
// words are not said, so the person was told they were on Organisations. Now the sign-in's focus waits while the list
// is read and the view needs an organisation; it is given when the list has opened it - or when the list's failure
// leaves the view on Organisations. Only fetch is replaced.
import React from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import { accountBlock, deferred, fakeServer, signInSteps, typeCode } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const reads = (tid) => Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
  (p) => [`GET /api/v1/tenants/${tid}/dashboard/${p}`, NOT_HERE]));
const h1 = () => screen.getByRole("heading", { level: 1 });
const OWNER = { role: "super_admin", tenant_id: null, email: "owner@example.test", department_scope: null };
const ORGS = [{ id: "o1", name: "Contoso", created_at: null, users: 1, invited: 0, employees: 3 }];
const settle = () => act(async () => { await new Promise((resolve) => { setTimeout(resolve, 60); }); });

// signed out at `hash`, then the owner's sign-in typed; the list of organisations answered by `list`
async function ownerSignsInAt(hash, list) {
  window.history.replaceState(null, "", `/${hash}`);
  fakeServer({ "GET /api/v1/setup/status": { body: { needed: false } }, ...signInSteps(OWNER), ...reads("o1"),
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
}

describe("a super administrator's sign-in: the view's name takes the focus once it says the view (R56-4 = A56-10)",
  () => {
    test("an organisation remembered: no focus while the heading says Organisations - its Overview's name once the "
      + "list has opened it", async () => {
      localStorage.setItem("phish_org", "o1");
      const held = deferred();
      await ownerSignsInAt("#/overview", () => held.promise);
      await settle();
      expect(h1()).toHaveTextContent("Organisations");
      expect(h1()).not.toHaveFocus();
      await act(async () => { held.resolve({ body: ORGS }); });
      await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
      await waitFor(() => expect(h1()).toHaveFocus());
    });

    test("an address naming the organisation: the same - the list's opening it does not drop the sign-in's focus",
      async () => {
        const held = deferred();
        await ownerSignsInAt("#/trends?org=o1", () => held.promise);
        await settle();
        expect(h1()).not.toHaveFocus();
        await act(async () => { held.resolve({ body: ORGS }); });
        await waitFor(() => expect(h1()).toHaveTextContent("Trends"));
        await waitFor(() => expect(h1()).toHaveFocus());
      });

    test("the list could not be read: the view stays Organisations - its name takes the focus then", async () => {
      localStorage.setItem("phish_org", "o1");
      await ownerSignsInAt("#/overview", NOT_HERE);
      await screen.findByRole("button", { name: "Try again" });
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(h1()).toHaveTextContent("Organisations");
    });

    test("... also at a sign-in after a sign-out whose list had failed (the failure is the last sign-in's)",
      async () => {
        localStorage.setItem("phish_org", "o1");
        const held = deferred();
        await ownerSignsInAt("#/overview", [NOT_HERE, () => held.promise]);
        const user = userEvent.setup({ delay: null });
        await screen.findByRole("button", { name: "Try again" });
        await user.click(within(accountBlock()).getByRole("button", { name: "Sign out" }));
        const email = await screen.findByLabelText("Email");
        await user.clear(email);
        await user.type(email, OWNER.email);
        await user.type(screen.getByLabelText("Password"), "a long passphrase here");
        await user.click(screen.getByRole("button", { name: "Sign in" }));
        await typeCode(user);
        await screen.findByRole("banner");
        await settle();
        expect(h1()).toHaveTextContent("Organisations");
        expect(h1()).not.toHaveFocus();
        await act(async () => { held.resolve({ body: ORGS }); });
        await waitFor(() => expect(h1()).toHaveTextContent("Overview"));
        await waitFor(() => expect(h1()).toHaveFocus());
      });

    test("a view that needs no organisation - Account: its name at once, the list still on its way", async () => {
      const held = deferred();
      await ownerSignsInAt("#/account", () => held.promise);
      await waitFor(() => expect(h1()).toHaveFocus());
      expect(h1()).toHaveTextContent("Account");
      await act(async () => { held.resolve({ body: ORGS }); });
    });
  });
