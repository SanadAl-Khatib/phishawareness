// Phase 8, X5 (N1018 - the re-review RX of FR1, RS2's sibling): the console's own error line - a Recompute or an
// Export that failed - is SAID from an alert region outside the shell, as the outside-country notice is: while the
// phone's menu is open `main` is inert, and a live region inside it is never announced. Said once: the banner in the
// page is the seen copy (with its Dismiss button), not a second alert. Only fetch and the window's width are faked.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";
import App from "./App.jsx";
import { deferred, fakeServer, signIn } from "./test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const READS = Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
  (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE]));
const FAILED = "Recompute failed: The scoring service is busy - try again in a moment.";
const phone = () => vi.stubGlobal("matchMedia", (q) => ({ media: q, matches: /max-width: (760|1080)px/.test(q),
  addEventListener() {}, removeEventListener() {} }));
// every alert region that holds the sentence - whether or not a query by role would see it
const alertsSaying = (text) => [...document.querySelectorAll('[role="alert"]')].filter((el) => el.textContent.includes(text));

describe("the console's error line is said from outside the shell (X5)", () => {
  test("a Recompute that fails while the phone's menu is open: said once, from a region that is never inert",
    async () => {
      phone();
      signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
      const late = deferred();
      fakeServer({ ...READS, "POST /api/v1/tenants/t1/recompute": () => late.promise });
      render(<App />);
      const user = userEvent.setup();
      await screen.findByRole("banner");
      await user.click(screen.getByRole("button", { name: /Recompute/ }));
      await user.click(screen.getByRole("button", { name: "Menu" }));
      expect(document.querySelector("main")).toHaveAttribute("inert");
      late.resolve({ status: 503, body: { detail: "The scoring service is busy - try again in a moment." } });
      await waitFor(() => expect(alertsSaying(FAILED)).toHaveLength(1));
      const [said] = alertsSaying(FAILED);
      expect(said.closest(".shell")).toBeNull();
      expect(said.closest("[inert]")).toBeNull();
      // seen in the page once the menu closes, with its Dismiss button - not a second alert
      await user.click(screen.getByRole("button", { name: "Close menu" }));
      const seen = screen.getByText(FAILED, { selector: ".main .banner" });
      expect(seen).not.toHaveAttribute("role");
      await user.click(within(seen).getByRole("button", { name: "Dismiss error" }));
      expect(screen.queryByText(FAILED, { selector: ".main .banner" })).toBeNull();
      expect(alertsSaying(FAILED)).toEqual([]);
    });

  test("an Export that fails on a wide window: said once too, the banner seen", async () => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({ ...READS, "GET /api/v1/tenants/t1/manage/export/employees.csv":
      { status: 500, body: { detail: "The export could not be made." } } });
    render(<App />);
    const user = userEvent.setup();
    await screen.findByRole("banner");
    await user.click(screen.getByRole("button", { name: /Export/ }));
    await waitFor(() => expect(alertsSaying("Export failed: The export could not be made.")).toHaveLength(1));
    expect(alertsSaying("Export failed: The export could not be made.")[0].closest(".shell")).toBeNull();
    expect(screen.getByText("Export failed: The export could not be made.", { selector: ".main .banner" }))
      .toBeInTheDocument();
  });
});
