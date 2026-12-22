// Phase 9c, G-b (the fourteenth check's fig-3; the manager's N3662): every sum a person can check by hand, worked out from
// what is WRITTEN - over many answers made as the engine makes them (engine.score_campaign, engine.weigh), from a run
// sent minutes ago to a campaign two years old. In a person's drawer: the steps' sum, the depth x the tier's weight = r,
// r x the weight = today's, the parts of the average, the average over the weights, the blend, the HRS from it, the
// Susceptibility Index; and no weight below 1 is written as 1. In the what-if: the HRS from the peak and the average. On
// the page: the worked example's equations. In a run's calculation: the depth x the weight = the risk. "By hand" is
// test/sums.js: whole numbers, a half rounded up. (How the decimals are chosen: figures.test.js.)
import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { describe, expect, test } from "vitest";
import ScoreCalculation from "./components/ScoreCalculation.jsx";
import ScoreExplanation from "./components/ScoreExplanation.jsx";
import { WhatIf } from "./components/WhatIf.jsx";
import { WHAT_IF_DAYS } from "./explainApi.js";
import { EXPLAINED, EXPLANATION_READ, MODEL, MODEL_READ } from "./test/explanation.js";
import { fakeServer, signIn } from "./test/server.js";
import { byHand, random } from "./test/sums.js";

const C = MODEL.constants;
const MODES = ["blend", "average", "peak"];
const total = (list, of) => list.reduce((sum, x) => sum + of(x), 0);
const to = (n, places) => Number(n.toFixed(places));

// a person's answers, `days` apart, with no new event: campaigns of random steps, tiers, reports and ages, and some they
// were only sent
function person(next, mode, alpha, ages) {
  const pick = (list) => list[Math.floor(next() * list.length)];
  const did = Array.from({ length: 1 + Math.floor(next() * 5) }, (_, i) => {
    const turns = next() < 0.2 ? 1 + Math.floor(next() * 6) : 0;
    const steps = Object.entries(C.CD_POINTS).filter(([stage]) => stage !== "chatbot_turn" && next() < 0.5);
    if (turns || !steps.length) steps.push(["chatbot_turn", Math.min((turns || 1) * C.CD_POINTS.chatbot_turn, C.CHATBOT_TURN_CAP)]);
    const rule = next() < 0.15 ? "protective" : next() < 0.2 ? "partial_credit" : null;
    const sum = total(steps, ([, points]) => points);
    const cd = to(rule === "protective" ? 0 : Math.min(sum, C.CD_CAP) * (rule ? C.REPORTED_AFTER_CLICK_MULTIPLIER : 1), 2);
    const tier = pick([1, 2, 3]);
    const r = rule === "protective" ? C.PROTECTIVE_CREDIT_R : to(cd * C.TIER_SEVERITY[tier], 2);
    return { rule, cd, tier, r, r_si: to(cd * C.TIER_SUSCEPTIBILITY[tier], 2), age: ages(next),
      steps: steps.map(([stage, points]) => ({ stage, points, words: stage })), id: `c${i}`,
      caps: r > C.CAMPAIGN_RISK_CAP ? [{ what: "risk", limit: C.CAMPAIGN_RISK_CAP, before: r }] : [] };
  });
  const sent = Array.from({ length: Math.floor(next() * 3) }, () => C.IGNORED_AFTER_DAYS + next() * 300);
  return (days) => {
    const ignored = sent.map((age, i) => ({ campaign_id: `s${i}`, campaign_name: `s${i}`, sent_at: EXPLAINED.live_at,
      days_since_sent: age + days, counts: true, age_days: age + days, w: 0.5 ** ((age + days) / C.DECAY_HALF_LIFE_DAYS) }));
    const scored = did.map((c) => {
      const w = 0.5 ** ((c.age + days) / C.DECAY_HALF_LIFE_DAYS);
      return { ...c, w, rw: Math.min(c.r, C.CAMPAIGN_RISK_CAP) * w, rw_si: Math.min(c.r_si, C.CAMPAIGN_RISK_CAP) * w };
    });
    const sum_w = total(scored, (c) => c.w);
    const under = Math.max(sum_w, C.EVIDENCE_FLOOR);
    const sum_w_si = sum_w + total(ignored, (c) => c.w);
    const average = Math.max(0, total(scored, (c) => c.rw) / under);
    const worst = scored.reduce((a, b) => (b.rw > a.rw ? b : a));
    const peak = Math.max(0, worst.rw);
    const blend = alpha * peak + (1 - alpha) * average;
    const hrs = to({ average, peak, blend }[mode], 1);
    return { ...EXPLAINED, as_of_days: days, mode, alpha, average, peak, blend, hrs, org_risk: hrs, sum_w, sum_w_si,
      ignored, si: to(total(scored, (c) => c.rw_si) / Math.max(sum_w_si, C.EVIDENCE_FLOOR), 1), peak_campaign_id: worst.id,
      campaigns: scored.map((c) => ({ campaign_id: c.id, campaign_name: c.id, effective_tier: c.tier, vector: "chatbot",
        steps: c.steps, cap: null, caps: c.caps, report_rule: c.rule, cd: c.cd, tier_weight_hrs: C.TIER_SEVERITY[c.tier],
        tier_weight_si: C.TIER_SUSCEPTIBILITY[c.tier], r: c.r, age_days: c.age + days, w: c.w, rw: c.rw,
        share: c.rw / under, r_si: c.r_si, rw_si: c.rw_si })) };
  };
}
const minutes = (next) => (next() * 200) / 1440;
const anyAge = (next) => (next() < 0.3 ? minutes(next) : next() * 800);

const lines = (block) => [...block.querySelectorAll(":scope > .ladder-caption")]
  .map((line) => [...line.children].map((part) => part.textContent));
// the first line whose words match, as the figures `words` and its value hold - or null
function read(all, words, value) {
  const line = all.find(([said, shown]) => words.test(said) && value.test(shown));
  return line && [...words.exec(line[0]).slice(1), ...value.exec(line[1]).slice(1)];
}
const MANY = 30_000;                                       // ms: hundreds of answers drawn, on a busy PC too
const F = "(-?\\d+(?:\\.\\d+)?)";

// every sum of the drawer's part that does not come out as it is written
function wrongIn(container, x) {
  const wrong = [];
  const holds = (what, work, places, written) => {
    const came = byHand(work, places);
    if (came !== written) wrong.push(`${what}: ${came} by hand, written ${written}`);
  };
  const blocks = [...container.querySelectorAll(".camp-item")].map(lines);
  const todays = {};
  const parts = [];
  blocks.slice(0, x.campaigns.length).forEach((block, i) => {
    const c = x.campaigns[i];
    const points = block.map(([, value]) => /^\+([\d.]+)$/.exec(value)?.[1]).filter(Boolean);
    const [sum] = read(block, /^the steps$/, new RegExp(`^= ${F}$`));
    holds("the steps", ({ num }) => ["0", ...points].map(num).reduce((a, b) => a.plus(b)), 2, sum);
    const risk = read(block, new RegExp(`^CD ${F} x Tier \\d's weight ${F}$`), new RegExp(`^= r ${F}$`));
    if (risk) holds("r", ({ num }) => num(risk[0]).times(num(risk[1])), 2, risk[2]);
    const r = read(block, new RegExp(`^r as it is added up: at most ${F}$`), /^was/)?.[0] || risk?.[2]
      || read(block, /^reported without engaging/, new RegExp(`, r ${F}$`))[0];
    const [weight, today] = read(block, new RegExp(`^x weight ${F} \\(.* old\\)$`), new RegExp(`^= ${F} today$`));
    holds(`${r} x ${weight}`, ({ num }) => num(r).times(num(weight)), 2, today);
    if (weight === "1" && c.w < 1) wrong.push(`a weight of ${c.w} written as 1`);
    todays[c.campaign_name] = today;
    parts.push(read(block, /^its part of the average$/, new RegExp(`^${F}$`))[0]);
  });
  const own = blocks.at(-1);
  const over = new RegExp(`${F} / max\\(${F}, ${F}\\)`);
  const [top, weights, floor, average] = read(own, new RegExp(`^the average: ${over.source}`), new RegExp(`^= ${F}$`));
  holds("the average", ({ num, max }) => max(num("0"), num(top).over(max(num(weights), num(floor)))), 2, average);
  if (weights === "1" && x.sum_w < 1) wrong.push(`a weights' sum of ${x.sum_w} written as 1`);
  holds("the parts of the average", ({ num, max }) => max(num("0"), parts.map(num).reduce((a, b) => a.plus(b))), 2, average);
  const [name, peak] = read(own, /^the peak: (.*)$/, new RegExp(`^= ${F}$`));
  holds("the peak", ({ num, max }) => max(num("0"), num(todays[name])), 2, peak);
  const b = read(own, new RegExp(`^the blend: ${F} x ${F} \\+ ${F} x ${F}$`), new RegExp(`^= ${F}$`));
  holds("the blend", ({ num }) => num(b[0]).times(num(b[1])).plus(num(b[2]).times(num(b[3]))), 2, b[4]);
  const [, before, hrs] = read(own, new RegExp(`^scored by the (\\w+)(?:: ${F})?$`), new RegExp(`^HRS ${F}$`));
  holds("the HRS", ({ num }) => num(before || { average, peak, blend: b[4] }[x.mode]), 1, hrs);
  const index = read(own, new RegExp(`^the Susceptibility Index: ${over.source}`), new RegExp(`^= ${F}$`));
  holds("the index", ({ num, max }) => num(index[0]).over(max(num(index[1]), num(index[2]))), 1, index[3]);
  return wrong;
}

describe("a person's drawer", () => {
  test.each([["a run sent minutes ago", minutes, 60], ["campaigns of any age", anyAge, 240]])(
    "%s: every sum comes out as it is written", (_, ages, many) => {
      const next = random(9);
      const wrong = [];
      for (let i = 0; i < many; i += 1) {
        const x = person(next, MODES[i % 3], Math.round(next() * 20) / 20, ages)(0);
        const { container } = render(<ScoreExplanation explanation={x} />);
        wrong.push(...wrongIn(container, x));
        cleanup();
      }
      expect(wrong).toEqual([]);
    }, MANY);

  test("an alpha of more decimals, set through the API, is written with them: its two parts make 1", () => {
    const x = person(random(4), "blend", 0.375, anyAge)(0);
    const { container } = render(<ScoreExplanation explanation={x} />);
    expect(wrongIn(container, x)).toEqual([]);
    expect(container).toHaveTextContent(/the blend: 0\.375 x [\d.]+ \+ 0\.625 x/);
  });
});

describe("the what-if", () => {
  const row = (name) => [...screen.getByText(name, { selector: "th" }).parentElement.querySelectorAll("td")]
    .map((td) => new RegExp(`^${F}`).exec(td.textContent)[1]);

  test.each(MODES)("each day's HRS comes from its peak and its average as written - %s", async (mode) => {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    const next = random(31);
    const wrong = [];
    for (let i = 0; i < 20; i += 1) {
      const alpha = Math.round(next() * 20) / 20;
      const at = person(next, mode, alpha, anyAge);
      fakeServer({ "GET /api/v1/tenants/t1/dashboard/employees/e1": { body: {
        employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk", hrs: 1, hrs_band: "Low",
        susceptibility_index: 1, org_risk: 1, summary: "", campaigns: [] } },
      [EXPLANATION_READ("t1", "e1")]: (q) => ({ body: at(Number(q.query.get("as_of_days") || 0)) }) });
      render(<WhatIf tenantId="t1" personId="e1" constants={C} />);
      await screen.findByText("HRS", { selector: "th" });
      const [hrs, peak, average, weights] = ["HRS", "The peak", "The average", "The weights' sum"].map(row);
      WHAT_IF_DAYS.forEach((days, d) => {
        const came = byHand(({ num }) => ({ average: num(average[d]), peak: num(peak[d]), blend: num(String(alpha))
          .times(num(peak[d])).plus(num((1 - alpha).toFixed(2)).times(num(average[d]))) }[mode]), 1);
        if (Number(came) !== Number(hrs[d])) wrong.push(`${days} days: ${came} by hand, written ${hrs[d]}`);
        if (weights[d] === "1" && at(days).sum_w < 1) wrong.push(`a weights' sum of ${at(days).sum_w} written as 1`);
      });
      cleanup();
    }
    expect(wrong).toEqual([]);
  }, MANY);
});

test("the page's worked example: each of its equations, whatever the mode and alpha", async () => {
  for (const [mode, alpha] of [["blend", 0.5], ["blend", 0.35], ["blend", 0.375], ["average", 0.7], ["peak", 0]]) {
    signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
    fakeServer({ [MODEL_READ("t1")]: { body: { ...MODEL, mode, alpha } } });
    render(<ScoreCalculation tenantId="t1" refreshKey={0} settings={{}} onSettings={() => {}} />);
    const text = (await screen.findByRole("heading", { name: "A worked example" })).closest(".panel").textContent;
    const products = [...text.matchAll(new RegExp(`${F} x ${F} = ${F}`, "g"))].map((found) => found.slice(1));
    expect(products).toHaveLength(5);                       // Tier 2, the index's, the residual, Tier 3, without a manager
    for (const [a, b, c] of products) expect(byHand(({ num }) => num(a).times(num(b)), 2)).toBe(String(Number(c)));
    const [, top, under, floor, average] = new RegExp(`${F} / max\\(${F}, ${F}\\) =\\s*${F}`).exec(text);
    expect(byHand(({ num, max }) => num(top).over(max(num(under), num(floor))), 2)).toBe(average);
    const [, hrs, shown] = new RegExp(`This organisation's HRS, [^:]*: ${F}, shown as ${F}`).exec(text);
    expect(byHand(({ num }) => num(hrs), 1)).toBe(shown);
    cleanup();
  }
});

test("the page writes one alpha, with all its decimals: the what-if, the formula, the worked example, the table", async () => {
  signIn({ role: "org_admin", tenant_id: "t1", email: "admin@example.test" });
  const at = person(random(4), "blend", 0.375, anyAge);
  fakeServer({ [MODEL_READ("t1")]: { body: { ...MODEL, mode: "blend", alpha: 0.375 } },
    "GET /api/v1/tenants/t1/dashboard/employees/e1": { body: {
      employee_id: "e1", full_name: "Ana Lima", department: "Finance", job_title: "Clerk", hrs: 1, hrs_band: "Low",
      susceptibility_index: 1, org_risk: 1, summary: "", campaigns: [] } },
    [EXPLANATION_READ("t1", "e1")]: (q) => ({ body: at(Number(q.query.get("as_of_days") || 0)) }) });
  const { container } = render(<ScoreCalculation tenantId="t1" refreshKey={0} settings={{ person: "e1" }}
    onSettings={() => {}} />);
  await screen.findByText("HRS", { selector: "th" });
  await screen.findByRole("heading", { name: "A worked example" });
  expect([...container.textContent.matchAll(/alpha (\d(?:\.\d+)?)/g)].map((found) => found[1]))
    .toEqual(["0.375", "0.375", "0.375"]);
  const share = screen.getByText(/^The peak's share \(the blend's alpha/, { selector: "th" }).parentElement;
  expect(share.querySelector("td").textContent).toBe("0.375");
});

test("a run's calculation: the depth x the tier's weight is the risk to its last decimal, whatever they did", () => {
  const points = Object.entries(C.CD_POINTS).filter(([stage]) => !/download|chatbot/.test(stage)).map(([, n]) => n);
  for (let did = 0; did < 2 ** points.length; did += 1) {
    const sum = total(points.filter((_, i) => did & (2 ** i)), (n) => n);
    for (const cd of [sum, to(sum * C.REPORTED_AFTER_CLICK_MULTIPLIER, 2)]) {
      for (const weight of Object.values(C.TIER_SEVERITY)) {
        expect(byHand(({ num }) => num(String(cd)).times(num(String(weight))), 2)).toBe(String(to(cd * weight, 2)));
      }
    }
  }
});
