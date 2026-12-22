// Phase 9c, CC-c (C7 - PLAN_PHASE9C_BUILD.md section 8; decision 32 (3); design calls N3563-N3565): the what-if on the page
// "How this score is calculated" - the score of the person a drawer's link names, today and 30, 90, 180 and 365 days ahead
// with no new event, each worked out by the server (the engine's own explanation, as of that day). It says that it assumes
// no new event, what makes the score fall - each campaign's weight, halved every half-life - and what does not: the average
// while the weights add up to the evidence floor, the portal's floor. A campaign only sent lowers the Susceptibility Index
// from 7 days after its send. Read-only: nothing is stored. The rules it writes are held to the engine that applies them.
// Only fetch is replaced.
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import ScoreCalculation from "./components/ScoreCalculation.jsx";
import { localDate } from "./time.js";
import { backend } from "./test/aiProvider.js";
import { AHEAD, EXPLANATION_READ, IGNORED, MODEL, MODEL_READ, ahead } from "./test/explanation.js";
import { deferred, fakeServer, signIn } from "./test/server.js";

const READ = EXPLANATION_READ("t1", "e1");
const person = (id, full_name) => ({ [`GET /api/v1/tenants/t1/dashboard/employees/${id}`]: { body: { employee_id: id,
  full_name, department: "Finance", job_title: "Clerk", hrs: 18.8, hrs_band: "Low", susceptibility_index: 24.5, org_risk: 18.8,
  summary: "", campaigns: [] } } });
const DOWN = { status: 500, body: { detail: "The server is busy." } };
const NAME = "Ana Lima's score if nothing more happens";
const flat = (text) => text.replace(/\s+/g, " ").trim();

function page(routes = {}, settings = { person: "e1" }) {
  signIn({ role: "dept_viewer", department_scope: "Finance" });         // everyone who sees People
  const server = fakeServer({ [MODEL_READ("t1")]: { body: MODEL }, ...person("e1", "Ana Lima"), [READ]: ahead(), ...routes });
  const view = render(<ScoreCalculation tenantId="t1" refreshKey={0} settings={settings} onSettings={() => {}} />);
  return { server, ...view };
}
const panel = async (name = NAME) => (await screen.findByRole("heading", { level: 2, name })).closest(".panel");
const row = (p, name) => [...within(p).getByRole("rowheader", { name }).parentElement.querySelectorAll("td")]
  .map((td) => flat(td.textContent));
const paragraphs = (p) => [...p.querySelectorAll("p")].map((x) => flat(x.textContent));

describe("a person's score ahead", () => {
  test("today and 30, 90, 180 and 365 days on, each with its day: the HRS in its band, and what it is made of", async () => {
    const { server } = page();
    const p = await panel();
    expect(server.sent(READ).map((r) => Number(r.query.get("as_of_days")))).toEqual([0, 30, 90, 180, 365]);
    expect(within(p).getAllByRole("columnheader").slice(1).map((th) => flat(th.textContent))).toEqual([
      ["Today", "2026-12-20"], ["In 30 days", "2027-01-19"], ["In 90 days", "2027-03-20"], ["In 180 days", "2027-06-18"],
      ["In 365 days", "2027-12-20"]].map(([words, day]) => `${words} ${localDate(`${day}T09:30:00Z`)}`));
    expect(row(p, "HRS")).toEqual(["18.8 Low", "17.7 Low", "15.8 Low", "13.8 Low", "6.7 Low"]);
    expect(row(p, "The peak")).toEqual(["20", "17.82", "14.14", "10", "4.9"]);
    expect(row(p, "The average")).toEqual(["17.5", "17.5", "17.5", "17.5", "8.58"]);
    expect(row(p, "The weights' sum")).toEqual(["2", "1.782", "1.414", "1", "0.49"]);
    expect(row(p, "The Susceptibility Index")).toEqual(["24.5", "24.5", "24.5", "24.5", "12"]);
    expect(p.querySelectorAll(".meter")).toHaveLength(5);
    expect(within(p).queryByRole("rowheader", { name: /only sent/ })).toBeNull();
  });

  test("it is the first thing on the page, and the formula is under it", async () => {
    page();
    await panel();
    expect(screen.getAllByRole("heading", { level: 2 }).slice(0, 2).map((h) => h.textContent)).toEqual([NAME, "The formula"]);
    expect(screen.queryByRole("heading", { name: "One person's score ahead" })).toBeNull();      // the hint for nobody's
  });

  test("what it assumes, what makes the score fall and what does not", async () => {
    page();
    expect(paragraphs(await panel())).toEqual([
      "Worked out now, from the events there are today, as if nothing more happens: no click, no report, no new campaign. "
        + "Nothing of it is stored.",
      "What makes it fall is time alone: each campaign's weight halves every 180 days, so the peak - the worst campaign as "
        + "it stands that day - falls from the first day.",
      "What time alone does not lower is the average, while the campaigns' weights add up to 1 or more: they all age "
        + "alike, so their average stays. It falls once the weights add up to less than 1. This organisation's HRS is the "
        + "blend, alpha 0.5.",
      "The Susceptibility Index is such an average too. A campaign the person was only sent counts in it as a 0 from 7 "
        + "days after its send, which can lower the index; a local run ended before then is not counted. This never "
        + "touches the HRS.",
    ]);
  });

  test("... as the engine applies it", () => {
    const engine = backend("scoring", "engine.py");
    for (const rule of ["        w = 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)\n", "    den_f = max(den, C.EVIDENCE_FLOOR)\n",
      "    hrs_average = max(0.0, min(num / den_f, 100.0))\n", "        worst = max(residuals)\n",
      "        counts = since >= wait\n        if counts:\n            den_si += w\n"]) expect(engine).toContain(rule);
    const route = backend("api", "routes_explain.py");
    expect(route).toContain("\nWHAT_IF_DAYS = (0, 30, 90, 180, 365)\n");
    expect(route).toContain("as_of=live_at + timedelta(days=as_of_days))\n");
  });

  test.each([["average", "This organisation's HRS is the average."], ["peak", "This organisation's HRS is the peak."]])(
    "the organisation scores by the %s: said", async (mode, words) => {
      page({ [READ]: ahead(() => ({ mode })) });
      expect(paragraphs(await panel())[2]).toMatch(new RegExp(`less than 1\\. ${words.replaceAll(".", "\\.")}$`));
    });

  test("an alpha of more decimals, set through the API: said whole", async () => {
    page({ [READ]: ahead(() => ({ alpha: 0.375 })) });
    expect(paragraphs(await panel())[2]).toMatch(/This organisation's HRS is the blend, alpha 0\.375\.$/);
  });

  test("the portal's floor holds it: said, with the first day it does", async () => {
    page({ [READ]: ahead((i) => (i < 2 ? {} : { hrs: 16, risk_floor: 16 })) });
    const p = await panel();
    expect(row(p, "HRS").slice(1)).toEqual(["17.7 Low", "16.0 Low", "16.0 Low", "16.0 Low"]);
    expect(paragraphs(p).at(-1)).toBe("The remediation portal's baseline floor holds this person's HRS at 16 or more, however "
      + "long nothing happens.");
  });

  test("campaigns only sent: how many are among the index's weights on each day", async () => {
    page({ [READ]: ahead((i) => ({ ignored: i ? IGNORED.map((c) => ({ ...c, counts: true })) : IGNORED })) });
    expect(row(await panel(), "Campaigns only sent, a 0 each in it")).toEqual(["1", "2", "2", "2", "2"]);
  });

  test("no campaign scored: said - there is nothing to fall", async () => {
    page({ [READ]: ahead(() => ({ campaigns: [], sum_w: 0, average: 0, peak: 0, peak_campaign_id: null, blend: 0, hrs: 0,
      si: 0 })) });
    const p = await panel();
    expect(row(p, "HRS")).toEqual(Array(5).fill("0.0 Low"));
    expect(paragraphs(p)[0]).toBe("No campaign is scored for this person yet, so there is nothing for time to lower.");
  });

  test("one of the reads failed: said, no table, and Try again reads them all again", async () => {
    let broken = true;
    const answer = ahead();
    const { server } = page({ [READ]: (request) => (broken && request.query.get("as_of_days") === "90" ? DOWN
      : answer(request)) });
    expect(await screen.findByText("Couldn't work out this person's score ahead: The server is busy.")).toBeInTheDocument();
    expect(screen.queryByRole("rowheader", { name: "HRS" })).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "The formula" })).toBeInTheDocument();        // the page stays
    broken = false;
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }));
    expect(row(await panel(), "HRS")[0]).toBe("18.8 Low");
    expect(server.sent(READ)).toHaveLength(10);
  });

  test("a person who has left: the server's sentence", async () => {
    const gone = { status: 404, body: { detail: "employee not found" } };
    page({ [READ]: gone, "GET /api/v1/tenants/t1/dashboard/employees/e1": gone });
    expect(await screen.findByText("Couldn't work out this person's score ahead: employee not found")).toBeInTheDocument();
  });

  test("another person: read anew, and a late answer of the first is never drawn as theirs", async () => {
    const late = deferred();
    const second = EXPLANATION_READ("t1", "e2");
    const { rerender } = page({ [READ]: () => late.promise, ...person("e2", "Ben Okoro"),
      [second]: ahead((i) => ({ employee_id: "e2", hrs: 40 - i, band: "Moderate" })) });
    await screen.findByText("Working out this person's score ahead...");
    rerender(<ScoreCalculation tenantId="t1" refreshKey={0} settings={{ person: "e2" }} onSettings={() => {}} />);
    const p = await panel("Ben Okoro's score if nothing more happens");
    late.resolve({ body: AHEAD[0] });
    await waitFor(() => expect(row(p, "HRS")).toEqual(["40.0 Moderate", "39.0 Moderate", "38.0 Moderate", "37.0 Moderate",
      "36.0 Moderate"]));
    expect(screen.queryByText(/Ana Lima/)).toBeNull();
  });
});

test("another person while the first one's is shown: gone at once, not kept until theirs comes", async () => {
  const { rerender } = page({ ...person("e2", "Ben Okoro"), [EXPLANATION_READ("t1", "e2")]: () => new Promise(() => {}) });
  await panel();
  rerender(<ScoreCalculation tenantId="t1" refreshKey={0} settings={{ person: "e2" }} onSettings={() => {}} />);
  expect(screen.getByText("Working out this person's score ahead...")).toBeInTheDocument();
  expect(screen.queryByText(NAME)).toBeNull();
});

describe("no person chosen", () => {
  test("the page is as before, and says at its end how to see a person's", async () => {
    const { server } = page({}, {});
    await screen.findByRole("heading", { level: 2, name: "The formula" });
    const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect([headings[0], headings.at(-1)]).toEqual(["The formula", "One person's score ahead"]);
    expect(paragraphs(await panel("One person's score ahead"))).toEqual(["To see a person's score in 30, 90, 180 and 365 days "
      + "if nothing more happens, open them on People and press \"How this score is calculated\" in their drawer."]);
    expect(server.sent(READ)).toHaveLength(0);
  });
});

test("through the console: the address names the person, and their score ahead is there", async () => {
  window.history.replaceState(null, "", "/#/calculation?person=e1");
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  fakeServer({ [MODEL_READ("t1")]: { body: MODEL }, ...person("e1", "Ana Lima"), [READ]: ahead(),
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map((x) => [`GET /api/v1/tenants/t1/dashboard/${x}`,
      DOWN])) });
  render(<App />);
  expect(row(await panel(), "HRS").at(-1)).toBe("6.7 Low");
  expect(window.location.hash).toBe("#/calculation?person=e1");
});
