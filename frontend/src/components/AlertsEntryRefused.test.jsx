// Phase 8's fix round, A-14 (WCAG 2.4.3): a Campaign alerts entry that the Account view refuses - its new recovery
// codes on screen - gives the focus back to the bell. The entry closed the region (the focused entry went with it) and
// App refused the move: the focus fell to the page's body, and the next Tab started from the top. The panel says why,
// as before; an entry that is not refused moves as before.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { accountBlock, fakeServer, signIn } from "../test/server.js";

const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const D = "/api/v1/tenants/t1/dashboard";
const CAMP = { campaign_id: "c1", name: "Invoice lure", vector: "credential_harvest", tier: 2, targets: 10,
  mean_depth: 1, opened: 5, clicked: 3, submitted: 2, reported: 5, seen: 0, department: null };
const SAVE_FIRST = "Save your new recovery codes first - they are shown only this once. Then choose "
  + "\"I have saved them\".";
const bell = () => screen.getByRole("button", { name: /^Campaign alerts/ });
const region = () => screen.queryByRole("region", { name: "Campaign alerts" });

async function console_() {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "operator", tenant_id: "t1", email: "op@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, NOT_HERE])), [`GET ${D}/campaigns`]: { body: [CAMP] },
    [`POST ${D}/campaigns/seen`]: { body: { status: "seen" } },          // opening marks what it shows (N1404)
    "GET /api/v1/tenants/t1/manage/campaigns": { body: [] },
    "POST /api/v1/auth/two-step/recovery-codes": { body: { recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] } },
    "GET /api/v1/auth/two-step": { body: { recovery_codes_left: 7 } } });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("a Campaign alerts entry the Account view refuses (A-14)", () => {
  test("the focus goes back to the bell - never to the page's body; the panel says why", async () => {
    const user = await console_();
    await user.click(within(accountBlock()).getByRole("link", { name: "Account" }));
    await user.click(await screen.findByRole("button", { name: "Make new recovery codes" }));
    await user.type(screen.getByLabelText("Code from your authenticator app"), "123456");
    await user.click(screen.getByRole("button", { name: "Make new codes" }));
    await screen.findByText("AAAA-BBBB-CCCC-DDDD");
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
    await user.click(bell());
    await user.click(within(region()).getByRole("button", { name: "Invoice lure: 2 submitted, 5 reported" }));
    expect(region()).toBeNull();
    expect(await screen.findByText(SAVE_FIRST)).toHaveAttribute("role", "alert");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Account");
    expect(bell()).toHaveFocus();
  });

  test("not refused: the entry moves as before - to Manage, the focus on its name", async () => {
    const user = await console_();
    await waitFor(() => expect(bell()).toHaveAccessibleName("Campaign alerts, 2 new"));
    await user.click(bell());
    await user.click(within(region()).getByRole("button", { name: "Invoice lure: 2 submitted, 5 reported" }));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Manage"));
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });
});
