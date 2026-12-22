// Phase 9c, CC-a (C4 - PLAN_PHASE9C_BUILD.md section 8; decisions 29 (1), 31 (1); A1: no accessibility work on the
// new parts): a person's drawer says how their score adds up, live now, from the explanation read alone - for each
// campaign its steps with their points, each cap, the report rule, x its tier's weight = r, x its decay weight =
// today's residual and its part of the average, with the effective tier and vector it was scored on; then the
// person's average, peak and blend, the mode the organisation scores by, the portal's floor when it lifts the score,
// the HRS and its band; "live now" beside the stored scores' "as of"; and a link to "How this score is calculated"
// for the person, through the drawer's onCalculation (the drawer is a dialog: the console makes the move - TR-08).
// The drawer's 9b parts draw whatever the explanation read answers: a failure is one line, a slow answer waits
// alone. Through App; only fetch is faked. A figure has the decimals its line needs to come out by hand (N3662): 100 x
// 0.7071 is 70.71, 100 x 0.707 is not; the parts 22.825 + 11.54 + 12.808 - 2.876 make 44.3. (Over many answers:
// ScoreSums.test.jsx.)
import React from "react";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "../App.jsx";
import { localDateTime } from "../time.js";
import { deferred, fakeServer, sections, signIn } from "../test/server.js";
import { CAMPAIGNS, EXPLANATION_READ, IGNORED, MODEL, MODEL_READ, explained, onlySent } from "../test/explanation.js";

const D = "/api/v1/tenants/t1/dashboard";
const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
const ROW = { employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk",
  seniority_level: "Junior", hrs: 57.5, hrs_band: "High", susceptibility_index: 41.5, org_risk: 57.5,
  campaigns_scored: 4 };
// the person API's stored rows (9b's parts): one campaign is enough to see them drawn
const PERSON = { employee_id: "e1", full_name: "Ana Lima", email: "ana.lima@example.test", department: "Finance",
  job_title: "Clerk", seniority_level: "Junior", hrs: 57.5, hrs_band: "High", susceptibility_index: 41.5,
  org_risk: 57.5, summary: "HRS 57.5/100 (High); susceptibility 41/100 across 4 campaign(s).", campaigns: [
    { campaign_id: "c1", campaign_name: "Invoice lure", tier: 2, vector: "credential_harvest", compromise_depth: 55,
      campaign_risk_severity: 71.5, campaign_risk_susceptibility: 66, penetration_ratio: 0.96, reported: false,
      breached: true, reasons: ["clicked the link", "submitted the fake form"] }] };
const TREND = { employee_id: "e1", points: [{ date: "2026-11-01", hrs: 50 }, { date: "2026-11-08", hrs: 57.5 }] };
const EXPLAIN = EXPLANATION_READ("t1", "e1");
const ADDS_UP = "How this score adds up";

async function drawer(routes = {}) {
  window.history.replaceState(null, "", "/");
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  const server = fakeServer({
    ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map((p) => [`GET ${D}/${p}`, NOT_HERE])),
    [`GET ${D}/employees`]: { body: [ROW] }, [`GET ${D}/employees/e1`]: { body: PERSON },
    [`GET ${D}/employees/e1/trend`]: { body: TREND }, [EXPLAIN]: { body: explained() },
    [MODEL_READ("t1")]: { body: MODEL }, ...routes,
  });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("link", { name: "People" }));
  await user.click(await screen.findByRole("button", { name: "Ana Lima" }));
  return { server, user, dialog: await screen.findByRole("dialog", { name: "Ana Lima" }) };
}
// the explanation's part of the drawer, once drawn: under its heading
async function addsUp(dialog) {
  return (await within(dialog).findByRole("heading", { level: 3, name: ADDS_UP })).parentElement;
}
// a block's lines, each [its words, its figure]
const lines = (block) => [...block.querySelectorAll(":scope > .ladder-caption")]
  .map((line) => [...line.children].map((part) => part.textContent));
const campaignBlocks = (part) => [...part.querySelectorAll(":scope > .camp-item")];

describe("each campaign: its steps with points, x tier, x weight = today's residual", () => {
  test("in the person API's order, named, with the tier and the concrete vector it was scored on", async () => {
    const { dialog } = await drawer();
    const blocks = campaignBlocks(await addsUp(dialog));
    expect(blocks).toHaveLength(5);                                // four campaigns, then the person's own lines
    expect(blocks.slice(0, 4).map((b) => [...b.querySelector(".row1").children].map((p) => p.textContent)))
      .toEqual([["Year-end bonus", "Tier 3 - credential harvest"], ["Invoice lure", "Tier 2 - credential harvest"],
        ["Helpdesk chat", "Tier 3 - chatbot"], ["Parcel notice", "Tier 1 - link only"]]);
  });

  test("every cap where it holds a figure back: the chatbot's turns, the depth, r as it is added up", async () => {
    const { dialog } = await drawer();
    const [capped] = campaignBlocks(await addsUp(dialog));
    expect(lines(capped)).toEqual([
      ["opened the email", "+2"], ["clicked the link", "+15"], ["dwelled >10s on the landing page", "+5"],
      ["focused a credential field", "+5"], ["submitted the fake form", "+30"],
      ["opened/downloaded the lure attachment", "+15"], ["engaged the chatbot for 5 turn(s)", "+30"],
      ["the chatbot's turns: at most 30", "was 40"],
      ["disclosed a secret/OTP to the chatbot", "+15"],
      ["the steps", "= 117"], ["the depth: at most 100", "was 117"],
      ["CD 100 x Tier 3's weight 1.6", "= r 160"], ["r as it is added up: at most 100", "was 160"],
      ["x weight 0.7071 (90 days old)", "= 70.71 today"], ["its part of the average", "22.825"],
    ]);
  });

  test("the gate's worked example: CD 55 x 1.3 = r 71.5, x 0.5 after 180 days = 35.75 - a breached step of 0",
    async () => {
      const { dialog } = await drawer();
      const [, invoice] = campaignBlocks(await addsUp(dialog));
      expect(lines(invoice)).toEqual([
        ["clicked the link", "+15"], ["dwelled >10s on the landing page", "+5"], ["focused a credential field", "+5"],
        ["submitted the fake form", "+30"], ["submitted password was found in a breach corpus", "+0"],
        ["the steps", "= 55"], ["CD 55 x Tier 2's weight 1.3", "= r 71.5"],
        ["x weight 0.5 (180 days old)", "= 35.75 today"], ["its part of the average", "11.54"],
      ]);
    });

  test("the report rules: after engaging the depth is partial credit; without engaging, the protective credit",
    async () => {
      const { dialog } = await drawer();
      const [, , chat, parcel] = campaignBlocks(await addsUp(dialog));
      expect(lines(chat)).toEqual([
        ["opened the email", "+2"], ["clicked the link", "+15"], ["engaged the chatbot for 6 turn(s)", "+30"],
        ["the chatbot's turns: at most 30", "was 48"], ["disclosed a secret/OTP to the chatbot", "+15"],
        ["the steps", "= 62"], ["reported after engaging: partial credit", "CD 24.8"],
        ["CD 24.8 x Tier 3's weight 1.6", "= r 39.68"], ["x weight 1 (0 days old)", "= 39.68 today"],
        ["its part of the average", "12.808"],
      ]);
      expect(lines(parcel)).toEqual([
        ["opened the email", "+2"], ["the steps", "= 2"],
        ["reported without engaging: the protective credit", "CD 0, r -10"],
        ["x weight 0.891 (30 days old)", "= -8.91 today"], ["its part of the average", "-2.876"],
      ]);
    });

  test("a cap of the Susceptibility Index's r, one the drawer has no words for, a campaign with no name, a day",
    async () => {
      // 0.6 days old: about a day - rounded, never cut down to 0
      const odd = { ...CAMPAIGNS[1], campaign_name: "", age_days: 0.6, w: 0.998,
        caps: [{ what: "risk_si", limit: 100, before: 140 }, { what: "something_new", limit: 5, before: 6 }] };
      const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ campaigns: [CAMPAIGNS[0], odd] }) } });
      const [, block] = campaignBlocks(await addsUp(dialog));
      expect(block.querySelector(".row1 .t")).toHaveTextContent(/^credential harvest$/);
      expect(lines(block).slice(-5)).toEqual([
        ["CD 55 x Tier 2's weight 1.3", "= r 71.5"],
        ["the Susceptibility Index's r as it is added up: at most 100", "was 140"],
        ["something new: at most 5", "was 6"],
        ["x weight 0.998 (1 day old)", "= 35.75 today"], ["its part of the average", "11.54"],
      ]);
    });
});

describe("the person's lines", () => {
  test("the average over the weights' sum and the evidence floor, the peak and its campaign, the blend, the mode, "
    + "the HRS in its band, the Susceptibility Index and the organisation risk", async () => {
    const { dialog } = await drawer();
    const person = campaignBlocks(await addsUp(dialog)).at(-1);
    expect(lines(person)).toEqual([
      ["the average: 137.23 / max(3.098, 1)", "= 44.3"],
      ["the peak: Year-end bonus", "= 70.71"],
      ["the blend: 0.5 x 70.711 + 0.5 x 44.297", "= 57.5"],
      ["scored by the blend", "HRS 57.5"],
      ["HRS 57.5 High", "from 50 up to 75"],
      ["the Susceptibility Index: 128.51 / max(3.098, 1)", "= 41.5"], ["the organisation risk", "57.5"],
    ]);
    expect(within(person).getByText("High")).toHaveClass("chip", "band-High");
  });

  test("the portal's floor when it lifts the score; the average or the peak when the organisation scores by it",
    async () => {
      const { dialog } = await drawer({ [EXPLAIN]: [
        { body: explained({ mode: "average", risk_floor: 60, hrs: 60, org_risk: 60 }) }] });
      expect(lines(campaignBlocks(await addsUp(dialog)).at(-1)).slice(3)).toEqual([
        ["scored by the average", "HRS 44.3"],
        ["the remediation portal's baseline floor holds it at", "HRS 60"],
        ["HRS 60 High", "from 50 up to 75"],
        ["the Susceptibility Index: 128.51 / max(3.098, 1)", "= 41.5"], ["the organisation risk", "60"],
      ]);
    });

  test("the blend at another alpha: alpha x the peak + (1 - alpha) x the average", async () => {
    const { peak, average } = explained();
    // 0.7 x 70.71 + 0.3 x 44.30 = 62.79: HRS 62.8, still High
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ alpha: 0.7, blend: 0.7 * peak + 0.3 * average,
      hrs: 62.8, org_risk: 62.8 }) } });
    expect(lines(campaignBlocks(await addsUp(dialog)).at(-1)).slice(2, 4)).toEqual([
      ["the blend: 0.7 x 70.71 + 0.3 x 44.3", "= 62.79"], ["scored by the blend", "HRS 62.8"]]);
  });

  test("the organisation risk of someone whose role weighs more: its own figure, not the HRS's", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ org_risk: 74.75 }) } });     // a manager: 57.5 x 1.3
    expect(lines(campaignBlocks(await addsUp(dialog)).at(-1)).at(-1)).toEqual(["the organisation risk", "74.8"]);
  });

  test("the peak: scored by it", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ mode: "peak", hrs: 70.7, org_risk: 70.7 }) } });
    expect(lines(campaignBlocks(await addsUp(dialog)).at(-1))[3]).toEqual(["scored by the peak", "HRS 70.7"]);
  });

  test("residuals below 0 make an average of 0, and the drawer says so", async () => {
    const parcel = CAMPAIGNS[3];
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ campaigns: [parcel], sum_w: parcel.w,
      average: 0, peak: 0, peak_campaign_id: "c4", blend: 0, hrs: 0, band: "Low", band_low: 0, band_high: 25, si: 0,
      org_risk: 0 }) } });
    expect(lines(campaignBlocks(await addsUp(dialog)).at(-1)).slice(0, 2)).toEqual([
      ["the average: -8.91 / max(0.891, 1) - below 0 counts as 0", "= 0"],
      ["the peak: Parcel notice", "= 0"],
    ]);
  });

  test("no campaign scored yet: no sums, the HRS of 0", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ campaigns: [], sum_w: 0, average: 0, peak: 0,
      peak_campaign_id: null, blend: 0, hrs: 0, band: "Low", band_low: 0, band_high: 25, si: 0, org_risk: 0 }) } });
    const part = await addsUp(dialog);
    expect(campaignBlocks(part)).toHaveLength(1);
    expect(lines(campaignBlocks(part)[0])).toEqual([
      ["no campaign scored yet", "0"], ["scored by the blend", "HRS 0"], ["HRS 0 Low", "from 0 up to 25"],
      ["the Susceptibility Index", "0"], ["the organisation risk", "0"],
    ]);
  });
});

// D1's explanation shape (Phase 9c, CC-c; design call N3562): a campaign the person was only sent is no part of the HRS;
// from 7 days after its send it is a 0 in the Susceptibility Index's own weights
describe("a campaign only sent: on the Susceptibility Index's side", () => {
  test("under the campaigns that scored, by its name: what it weighs in the index, or that it does not yet", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: onlySent() } });
    const blocks = campaignBlocks(await addsUp(dialog));
    expect(blocks).toHaveLength(7);
    expect(blocks.slice(4, 6).map((b) => [...b.querySelector(".row1").children].map((p) => p.textContent)))
      .toEqual([["Rota change", "only sent"], ["Parcel pickup", "only sent"]]);
    expect(blocks.slice(4, 6).map(lines)).toEqual([
      [["sent, and nothing done with it", "not in the HRS"],
        ["in the Susceptibility Index from 7 days after its send, 3 so far", "not yet"]],
      [["sent, and nothing done with it", "not in the HRS"],
        ["in the Susceptibility Index: a 0 of weight 0.955 (12 days old)", "= 0"]]]);
  });

  test("the index adds up over its own weights, and says whose they count; the HRS's lines are as without them",
    async () => {
      const { dialog } = await drawer({ [EXPLAIN]: { body: onlySent() } });
      const person = lines(campaignBlocks(await addsUp(dialog)).at(-1));
      expect(person.slice(0, 5)).toEqual([["the average: 137.23 / max(3.098, 1)", "= 44.3"],
        ["the peak: Year-end bonus", "= 70.71"], ["the blend: 0.5 x 70.711 + 0.5 x 44.297", "= 57.5"],
        ["scored by the blend", "HRS 57.5"], ["HRS 57.5 High", "from 50 up to 75"]]);
      expect(person.slice(5)).toEqual([
        ["the Susceptibility Index: 128.51 / max(4.053, 1) - with 1 only sent", "= 31.7"],
        ["the organisation risk", "57.5"]]);
    });

  test("a wait that is nearly over is not called over", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: onlySent({ sum_w_si: 3.098, si: 41.5,
      ignored: [{ ...IGNORED[0], campaign_name: "", days_since_sent: 6.9 }] }) } });
    const [, , , , one, person] = campaignBlocks(await addsUp(dialog));
    expect(one.querySelector(".t")).toHaveTextContent(/^a campaign with no name$/);
    expect(lines(one)[1]).toEqual(["in the Susceptibility Index from 7 days after its send, 6 so far", "not yet"]);
    expect(lines(person)[5][0]).toBe("the Susceptibility Index: 128.51 / max(3.098, 1)");
  });

  test("only ever sent campaigns: none scored, and each is there; two of them count", async () => {
    const both = IGNORED.map((c) => ({ ...c, counts: true }));
    const { dialog } = await drawer({ [EXPLAIN]: { body: onlySent({ campaigns: [], ignored: both, sum_w: 0, average: 0,
      peak: 0, peak_campaign_id: null, blend: 0, hrs: 0, band: "Low", band_low: 0, band_high: 25, si: 0, org_risk: 0 }) } });
    const blocks = campaignBlocks(await addsUp(dialog));
    expect(blocks).toHaveLength(3);
    expect(lines(blocks.at(-1))).toEqual([["no campaign scored yet", "0"], ["scored by the blend", "HRS 0"],
      ["HRS 0 Low", "from 0 up to 25"], ["the Susceptibility Index", "0"], ["the organisation risk", "0"]]);
  });
});

describe("live now, beside the stored scores' as of", () => {
  test("the time it was worked out and the time the stored scores were", async () => {
    const { dialog } = await drawer();
    const said = (await addsUp(dialog)).querySelector(".as-of");
    expect(said).toHaveTextContent(`Live now (${localDateTime("2026-12-20T09:30:00Z")}) - the scores above are as of `
      + `${localDateTime("2026-12-19T22:00:00Z")}.`);
    expect([...said.querySelectorAll("time")].map((t) => t.getAttribute("dateTime")))
      .toEqual(["2026-12-20T09:30:00Z", "2026-12-19T22:00:00Z"]);
  });

  test("none stored yet: it says so", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ scores_as_of: null }) } });
    expect((await addsUp(dialog)).querySelector(".as-of")).toHaveTextContent(
      `Live now (${localDateTime("2026-12-20T09:30:00Z")}) - no Recompute has stored the scores above yet.`);
  });
});

describe("the drawer's 9b parts draw whatever the explanation read answers", () => {
  const nineB = async (dialog) => {
    expect(dialog.querySelector(".score-head .big")).toHaveTextContent(/^57\.5$/);
    expect(within(dialog).getByText(PERSON.summary)).toBeInTheDocument();
    expect(await within(dialog).findByRole("heading", { level: 3, name: "HRS trend - last 2 weeks" }))
      .toBeInTheDocument();
    expect(within(dialog).getByRole("heading", { level: 3, name: "Compromise depth by campaign" })).toBeInTheDocument();
    expect(within(dialog).getAllByRole("list", { name: "Stages" })).toHaveLength(1);
  };

  test("a failed read: one line for it, the rest as before - no heading of its own, no link", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { status: 500, body: { detail: "The server is busy." } } });
    await within(dialog).findByText("Couldn't load how this score adds up: The server is busy.");
    await nineB(dialog);
    expect(within(dialog).queryByRole("heading", { name: ADDS_UP })).toBeNull();
    expect(within(dialog).queryByRole("button", { name: "How this score is calculated" })).toBeNull();
  });

  test("an answer of another shape is a failed read", async () => {
    const { dialog } = await drawer({ [EXPLAIN]: { body: explained({ employee_id: "e2" }) } });
    await within(dialog).findByText("Couldn't load how this score adds up: The server did not answer properly (200) "
      + "- try again in a moment.");
    await nineB(dialog);
  });

  test("a slow read: the rest drawn meanwhile, the explanation when it comes", async () => {
    const late = deferred();
    const { dialog } = await drawer({ [EXPLAIN]: () => late.promise });
    await nineB(dialog);
    expect(within(dialog).getByText("Working out how this score adds up...")).toBeInTheDocument();
    expect(within(dialog).queryByRole("heading", { name: ADDS_UP })).toBeNull();
    late.resolve({ body: explained() });
    await addsUp(dialog);
    expect(within(dialog).queryByText("Working out how this score adds up...")).toBeNull();
    await nineB(dialog);
  });

  test("a failed person read: the drawer's own line, as before", async () => {
    const { dialog } = await drawer({ [`GET ${D}/employees/e1`]: { status: 500, body: { detail: "Gone away." } } });
    await within(dialog).findByText("Couldn't load: Gone away.");
    expect(within(dialog).queryByRole("heading", { name: ADDS_UP })).toBeNull();
  });
});

describe("the link to the page", () => {
  test("closes the drawer and shows How this score is calculated for the person - its address names them",
    async () => {
      const { user, dialog } = await drawer();
      await addsUp(dialog);
      await user.click(within(dialog).getByRole("button", { name: "How this score is calculated" }));
      await waitFor(() => expect(screen.getByRole("heading", { level: 1 }))
        .toHaveTextContent("How this score is calculated"));
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(window.location.hash).toBe("#/calculation?person=e1");
    });
});
