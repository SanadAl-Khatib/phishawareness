// Phase 8's fix round, A-7 (WCAG 4.1.3): People and the Overview say "Loading ..." from their skeleton's status region;
// when the read failed, the skeleton went with its region and the failure line came with no role - nothing more was
// heard, and the person waited for a page that would not come. The failure line is an alert, as the console's other
// failure banners.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, sections, signIn } from "../test/server.js";

const D = "/api/v1/tenants/t1/dashboard";
const DOWN = { status: 503, body: { detail: "The scores are being recomputed." } };

async function console_(routes) {
  window.history.replaceState(null, "", "/#/overview");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend", "employees"].map(
    (p) => [`GET ${D}/${p}`, { body: [] }])), "GET /api/v1/tenants/t1/manage/campaigns": { body: [] }, ...routes });
  render(<App />);
  await screen.findByRole("banner");
  return userEvent.setup();
}

describe("a failed read of People or the Overview is said (A-7)", () => {
  test("the Overview: its failure is an alert", async () => {
    await console_({ [`GET ${D}/summary`]: DOWN });
    const alert = await within(screen.getByRole("main")).findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't load overview: The scores are being recomputed.");
  });

  test("People: its failure is an alert", async () => {
    const user = await console_({ [`GET ${D}/employees`]: DOWN });
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    const alert = await within(screen.getByRole("main")).findByRole("alert");
    expect(alert).toHaveTextContent("Couldn't load people: The scores are being recomputed.");
  });
});
