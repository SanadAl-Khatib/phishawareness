// Phase 8, RA9 (the accessibility review of 29 Nov, "words"; the manager's calls): one wording for one thing, and
// nothing a screen reader reads as a code. (b) The Overview's trend says "n people at High or Critical" as Trends
// does, and Trends' table header says "High or Critical"; (c) the person's drawer: "/ 100 HRS" is heard "out of 100",
// "breached password" in full, a campaign's tier heard as "Tier 2" or "Tier not known" (the eye keeps "T2" / "T-");
// (d) the period table's dates are written as the summary and the axis write them, in a <time>; (e) a department
// viewer's Overview is not "across the organisation"; (f) People's heading says its sort in full and does not repeat
// the view's name, "Suscept." is "Susceptibility"; (g) the "To review" panel does not repeat the view's name. (a),
// "pts" -> "points", is pinned where it was: TrendsLook.test.jsx. Through the real components; only fetch is faked.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { fakeServer, sections, signIn } from "../test/server.js";
import { noExplanation } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read
import { shortDay } from "../time.js";
import Trends from "./Trends.jsx";

const D = "/api/v1/tenants/t1/dashboard";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const SUMMARY = (department = null) => ({ employees: 12, scored: 10, campaigns: 2,
  band_distribution: { Low: 4, Moderate: 3, High: 2, Critical: 1 }, mean_hrs: 41.5, max_hrs: 88.2,
  mean_susceptibility: 37.1, employees_with_breached_submission: 1, scope: { department },
  scores_as_of: "2026-11-28T09:30:00+00:00" });
const POINT = (i, hrs, atRisk = 3) => ({ date: `2026-11-2${i}`, mean_hrs: hrs, high_or_critical: atRisk, n: 10 });
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 };
const CAMPAIGN = (id, name, tier, breached) => ({ campaign_id: id, campaign_name: name, tier,
  vector: "link_only", compromise_depth: 30, campaign_risk_severity: 41, campaign_risk_susceptibility: 30,
  penetration_ratio: 0.5, reported: false, breached, reasons: ["Opened the email"] });
const PERSON = { employee_id: "e1", full_name: "Ana Lima", email: "ana.lima@example.test", department: "Finance",
  job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20,
  summary: "", campaigns: [CAMPAIGN("c1", "Invoice lure", 2, true), CAMPAIGN("c2", "Parcel notice", null, false)] };

function console_(profile = {}, routes = {}) {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test", ...profile });
  fakeServer({
    [`GET ${D}/summary`]: { body: SUMMARY(profile.department_scope || null) },
    [`GET ${D}/departments`]: { body: [] }, [`GET ${D}/campaigns`]: { body: [] },
    [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42)] } },
    [`GET ${D}/employees`]: { body: [ROW] }, [`GET ${D}/employees/e1`]: { body: PERSON },
    [`GET ${D}/employees/e1/trend`]: NOT_HERE, ...noExplanation("t1", "e1"), ...routes,
  });
  render(<App />);
  return userEvent.setup();
}
const panelOf = (heading) => screen.getByRole("heading", { name: heading }).closest(".panel");

describe("(b) one wording for the people at High or Critical", () => {
  test.each([[3, "3 people at High or Critical"], [1, "1 person at High or Critical"]])(
    "the Overview's trend counts %i as Trends does: %s", async (atRisk, words) => {
      console_({}, { [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42, atRisk)] } } });
      await screen.findByRole("heading", { name: "Org HRS trend" });
      expect(within(panelOf("Org HRS trend")).getByText(words)).toHaveClass("trend-foot");
    });

  test("Trends' period table heads that column with the same words", async () => {
    fakeServer({ [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42)] } } });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    expect(await screen.findByRole("columnheader", { name: "High or Critical" })).toBeInTheDocument();
  });
});

describe("(c) the person's drawer says its score, its tags and its tiers in words", () => {
  async function drawer() {
    const user = console_();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
    const dialog = await screen.findByRole("dialog", { name: "Ana Lima" });
    await within(dialog).findByText("Invoice lure");
    return dialog;
  }

  test("\"/ 100\" is seen, \"out of 100\" is heard - as on Trends", async () => {
    const of = (await drawer()).querySelector(".score-head .of");
    expect(within(of).getByText("/ 100")).toHaveAttribute("aria-hidden", "true");
    expect(within(of).getByText("out of 100")).toHaveClass("sr-only");
    expect(of).toHaveTextContent(/HRS$/);
  });

  test("a breached password is said in full", async () => {
    const dialog = await drawer();
    expect(within(dialog).getByText("breached password")).toHaveClass("tag", "breached");
    expect(within(dialog).queryByText("breached pwd")).toBeNull();
  });

  test("a campaign's tier: the eye sees \"T2\" or \"T-\", a screen reader hears \"Tier 2\" or \"Tier not known\"", async () => {
    const dialog = await drawer();
    const tiers = [...dialog.querySelectorAll(".camp-item .tier")];
    expect(tiers).toHaveLength(2);
    expect(within(tiers[0]).getByText("T2")).toHaveAttribute("aria-hidden", "true");
    expect(within(tiers[0]).getByText("Tier 2")).toHaveClass("sr-only");
    expect(within(tiers[1]).getByText("T-")).toHaveAttribute("aria-hidden", "true");
    expect(within(tiers[1]).getByText("Tier not known")).toHaveClass("sr-only");
  });
});

describe("(d) the period table writes its dates as the summary and the axis do", () => {
  test("each period's date in a <time> carrying the day itself; the latest still tagged", async () => {
    fakeServer({ [`GET ${D}/trend`]: { body: { points: [POINT(2, 40), POINT(9, 42)] } } });
    render(<main><Trends tenantId="t1" refreshKey={0} scope={null} /></main>);
    const table = within(await screen.findByRole("region", { name: "Period detail" })).getByRole("table");
    const heads = within(table).getAllByRole("rowheader");
    expect(heads.map((h) => h.textContent)).toEqual([shortDay("2026-11-22"), `${shortDay("2026-11-29")} latest`]);
    expect(heads.map((h) => h.querySelector("time")?.getAttribute("dateTime"))).toEqual(["2026-11-22", "2026-11-29"]);
  });
});

describe("(e) the Overview's line says what it covers", () => {
  test("a department viewer's: their department, not the organisation", async () => {
    console_({ role: "dept_viewer", department_scope: "Finance" });
    await screen.findByRole("heading", { level: 1, name: "Overview" });
    expect(document.querySelector(".page-sub")).toHaveTextContent(/^Finance - Risk across the department at a glance$/);
  });

  test("... and on the department viewer's other views, each view's own line", async () => {
    const user = console_({ role: "dept_viewer", department_scope: "Finance" });
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    await screen.findByRole("heading", { level: 1, name: "People" });
    expect(document.querySelector(".page-sub"))
      .toHaveTextContent(/^Finance - Each person's scores, band and department$/);
  });

  test("an organisation administrator's: the organisation", async () => {
    console_();
    await screen.findByRole("heading", { level: 1, name: "Overview" });
    expect(document.querySelector(".page-sub")).toHaveTextContent(/^Risk across the organisation at a glance$/);
  });
});

describe("(f) and (g) a panel's heading does not repeat the view's name, and says its sort in full", () => {
  test("People: \"All people - sorted by HRS (descending)\", then by Name (ascending); \"Susceptibility\"", async () => {
    const user = console_();
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "People" }));
    expect(await screen.findByRole("heading", { level: 2, name: "All people - sorted by HRS (descending)" }))
      .toBeInTheDocument();
    await user.click(within(screen.getByRole("columnheader", { name: "Name" })).getByRole("button"));
    expect(screen.getByRole("heading", { level: 2, name: "All people - sorted by Name (ascending)" }))
      .toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Susceptibility" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: /^People/ }).map((h) => h.tagName)).toEqual(["H1"]);
  });

  test("To review: the view's name is its h1 only; the panel is \"What the sign-in watch noticed\"", async () => {
    const user = console_({}, { "GET /api/v1/review": { body: { entries: [] } } });
    await screen.findByRole("banner");
    await user.click(within(sections()).getByRole("link", { name: "To review" }));
    expect(await screen.findByRole("heading", { level: 2, name: "What the sign-in watch noticed" }))
      .toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "To review" }).map((h) => h.tagName)).toEqual(["H1"]);
  });
});
