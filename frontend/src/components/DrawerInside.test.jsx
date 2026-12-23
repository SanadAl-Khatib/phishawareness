// Phase 8, RA12 (the accessibility review of 29 Nov): the inside of a person's drawer is built for a screen reader as
// it is for the eye. (a) Its section titles are headings under the person's name (the dialog's h2), as Trends' are;
// (b) the compromise-depth ladder says, stage by stage, whether the stage was reached - not by fill and bold only;
// (c) "Loading..." is a status region, and the same region says when the person could not be read - the focus is
// on Close, so a line found only by reading was never heard. Through App; only fetch is faked.
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { declsOf, outside } from "../test/css.js";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";
import { noExplanation } from "../test/explanation.js";  // Phase 9c (C4): the drawer's explanation read

const EMPLOYEES = "GET /api/v1/tenants/t1/dashboard/employees";
const PERSON_READ = "GET /api/v1/tenants/t1/dashboard/employees/e1";
const TREND_READ = "GET /api/v1/tenants/t1/dashboard/employees/e1/trend";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20, campaigns_scored: 2 };
const CAMPAIGN = (id, name, vector, reasons) => ({ campaign_id: id, campaign_name: name, tier: 2, vector,
  compromise_depth: 30, campaign_risk_severity: 41, campaign_risk_susceptibility: 30, penetration_ratio: 0.5,
  reported: false, breached: false, reasons });
const PERSON = { employee_id: "e1", full_name: "Ana Lima", email: "ana.lima@example.test", department: "Finance",
  job_title: "Clerk", seniority_level: "Junior", hrs: 62, hrs_band: "High", susceptibility_index: 30, org_risk: 20,
  summary: "", campaigns: [
    CAMPAIGN("c1", "Invoice lure", "credential_harvest",
      ["Opened the email", "Clicked the link", "Dwelled 40 s on the page"]),
    CAMPAIGN("c2", "Parcel notice", "link_only", ["Opened the email"]),
  ] };
const TREND = { employee_id: "e1", points: [{ date: "2026-11-01", hrs: 50 }, { date: "2026-11-08", hrs: 62 }] };

async function drawer(routes = {}) {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
      (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])),
    [EMPLOYEES]: { body: [ROW] }, [PERSON_READ]: { body: PERSON }, [TREND_READ]: { body: TREND }, ...noExplanation("t1", "e1"), ...routes,
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("link", { name: "People" }));
  await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
  return screen.findByRole("dialog", { name: "Ana Lima" });
}
// a list item's words for the eye: without what only a screen reader is told
const seen = (item) => [...item.childNodes].filter((n) => !(n.classList && n.classList.contains("sr-only")))
  .map((n) => n.textContent).join("");

describe("(a) the drawer's section titles are headings under the person's name", () => {
  test("the trend's and the campaigns' titles are level-3 headings; the person's name is the level-2 one", async () => {
    const dialog = await drawer();
    expect(within(dialog).getByRole("heading", { level: 2, name: "Ana Lima" })).toBeInTheDocument();
    expect(await within(dialog).findByRole("heading", { level: 3, name: "HRS trend - last 2 weeks" }))
      .toHaveClass("section-label");
    expect(within(dialog).getByRole("heading", { level: 3, name: "Compromise depth by campaign" }))
      .toHaveClass("section-label");
  });

  test("a trend that could not be read keeps its title as a heading, its failure under it", async () => {
    const dialog = await drawer({ [TREND_READ]: { status: 500, body: { detail: "The server is busy." } } });
    const title = await within(dialog).findByRole("heading", { level: 3, name: "HRS trend" });
    expect(title.parentElement).toHaveTextContent("Couldn't load trend: The server is busy.");
  });
});

describe("(b) the ladder says, stage by stage, which stages were reached", () => {
  test("each campaign's ladder is a list of its stages, each one reached or not reached in words", async () => {
    const dialog = await drawer();
    await within(dialog).findByText("Invoice lure");
    const [harvest, link] = within(dialog).getAllByRole("list", { name: "Stages" });
    const items = (list) => within(list).getAllByRole("listitem").map((item) => item.textContent);
    expect(items(harvest)).toEqual(["Open, reached", "Click, reached", "Dwell, reached", "Focus, not reached",
      "Type, not reached", "Submit, not reached"]);
    expect(items(link)).toEqual(["Open, reached", "Click, not reached"]);
  });

  // F-c (R11-1): a campaign opened, then reported without engaging - the engine's reason stands alone, and the
  // explanation under the ladder still lists the opened email: neither the ladder nor its caption says it was not reached
  test("a campaign reported without engaging says no step was counted, and why - its caption the depth alone", async () => {
    const reported = { ...CAMPAIGN("c3", "Gift card", "link_only",
      ["reported the simulation without engaging with it (protective)"]), compromise_depth: 0, penetration_ratio: 0,
      reported: true };
    const dialog = await drawer({ [PERSON_READ]: { body: { ...PERSON, campaigns: [...PERSON.campaigns, reported] } } });
    const block = (name) => within(dialog).getByText(name).closest(".camp-item");
    await within(dialog).findByText("Gift card");
    expect(block("Gift card")).toHaveTextContent(/Open, not countedClick, not counted/);
    expect(block("Gift card")).toHaveTextContent("Not counted: reported without engaging, so no step counts.");
    expect(block("Gift card").textContent).not.toMatch(/reached/);
    expect([...block("Gift card").querySelectorAll(".ladder-caption")].pop().textContent).toBe("link onlydepth 0");
    expect(block("Parcel notice").textContent).not.toMatch(/counted/);
    expect(block("Parcel notice").querySelector(".ladder-caption").textContent).toBe("link onlydepth 30 - reached 50%");
  });

  // the user's answer of 22 December (H-d): all there is to do on a sign-in page is 57 points of 57 - the server's share 1,
  // no more 0.851 - and 15 + 5 + 5 + 10 = 35 of 57 its 0.614
  test("a person who went all the way reached 100%, one who typed and did not send 61%", async () => {
    const all = { ...CAMPAIGN("c3", "Gift card", "credential_harvest", ["submitted the fake form"]),
      compromise_depth: 57, penetration_ratio: 1 };
    const typed = { ...CAMPAIGN("c4", "Payslip", "credential_harvest", ["typed credentials without submitting"]),
      compromise_depth: 35, penetration_ratio: 0.614 };
    const dialog = await drawer({ [PERSON_READ]: { body: { ...PERSON, campaigns: [all, typed] } } });
    const caption = (name) => within(dialog).getByText(name).closest(".camp-item").querySelector(".ladder-caption");
    await within(dialog).findByText("Gift card");
    expect(caption("Gift card").textContent).toBe("credential harvestdepth 57 - reached 100%");
    expect(caption("Payslip").textContent).toBe("credential harvestdepth 35 - reached 61%");
  });

  test("the list looks as the ladder did: no marker, no indent, no gap above or below", () => {
    const ladder = declsOf(outside(), ".ladder");
    expect(ladder).toMatch(/list-style:\s*none/);
    expect(ladder).toMatch(/(^|[;\s])margin:\s*0\s*(;|$)/);
    expect(ladder).toMatch(/(^|[;\s])padding:\s*0\s*(;|$)/);
    expect(ladder).toMatch(/display:\s*flex/);
  });

  test("the eye still sees the stage's short word only; the reached ones are still filled", async () => {
    const dialog = await drawer();
    await within(dialog).findByText("Invoice lure");
    const [harvest] = within(dialog).getAllByRole("list", { name: "Stages" });
    const rungs = within(harvest).getAllByRole("listitem");
    expect(rungs.map(seen)).toEqual(["Open", "Click", "Dwell", "Focus", "Type", "Submit"]);
    for (const rung of rungs) expect(rung.querySelector(".sr-only")).not.toBeNull();
    expect(rungs.map((rung) => rung.classList.contains("reached"))).toEqual([true, true, true, false, false, false]);
  });
});

describe("(c) what the drawer says while it reads the person is a status", () => {
  test("\"Loading...\" is a status region, and the same region says when the person could not be read", async () => {
    const late = deferred();
    const dialog = await drawer({ [PERSON_READ]: () => late.promise });
    const status = within(dialog).getByRole("status");
    expect(status).toHaveTextContent("Loading...");
    late.resolve({ status: 500, body: { detail: "The server is busy - try again in a moment." } });
    expect(await within(dialog).findByText("Couldn't load: The server is busy - try again in a moment."))
      .toBe(status);
    expect(status).toHaveAttribute("role", "status");
  });

  test("once the person is read, nothing in the drawer still says it is loading", async () => {
    const dialog = await drawer();
    await within(dialog).findByText("Invoice lure");
    expect(within(dialog).queryByText("Loading...")).toBeNull();
  });
});
