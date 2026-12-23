// Phase 9c, CC-a (C5 - PLAN_PHASE9C_BUILD.md section 8; decisions 30 (1), 31 (1), 46 (1), 47 (1)): the page "How this
// score is calculated". Its numbers are pinned to constants.py, read as text (the ScoringFormula.test.jsx pattern):
// the server's answer here is built from constants.py and learned.py as they are - each constant by its name, BANDS
// as each band's lower bound (routes_explain.constants_now's rule, N3350), the learned values by column (N3351) - and
// the organisation's mode and alpha are config.py's defaults; the page draws them, and every figure expected below is
// the gate's (GATE1_PHASE9C.md 3.7 (5)) or worked out by hand from today's constants. So a change of constants.py, or
// of the page's arithmetic, turns this file red. The rules the page writes are held to the engine that applies them
// (engine.py, recipients.py, sim_schemas.py). Only fetch is replaced.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import React from "react";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import App from "./App.jsx";
import ScoreCalculation from "./components/ScoreCalculation.jsx";
import { fakeServer, sections, signIn } from "./test/server.js";
import { MODEL_READ } from "./test/explanation.js";

const repo = join(process.cwd(), "..");                                    // run from frontend/
const read = (...path) => readFileSync(join(repo, ...path), "utf-8");
const constantsPy = () => read("backend", "app", "scoring", "constants.py");
const learnedPy = () => read("backend", "app", "scoring", "learned.py");
const engine = () => read("backend", "app", "scoring", "engine.py");

// --- constants.py, read as text ---
// a number at the module's top level: `NAME = 1.0  # ...`
const scalar = (text, name) => {
  const found = new RegExp(`\\n${name} = (-?\\d+(?:\\.\\d+)?)\\b`).exec(text);
  expect(found, name).not.toBeNull();
  return Number(found[1]);
};
// a table of numbers: `NAME = {"key": 1, ...}` or `{1: 1.0, ...}` - its keys as text, as the server serves them
const table = (text, name) => {
  const found = new RegExp(`\\n${name} = \\{([^}]*)\\}`).exec(text);
  expect(found, name).not.toBeNull();
  const body = found[1].replace(/#[^\n]*/g, "");
  return Object.fromEntries([...body.matchAll(/"?(\w+)"?: (-?\d+(?:\.\d+)?)/g)].map(([, k, v]) => [k, Number(v)]));
};
const SCALARS = ["DWELL_THRESHOLD_SECONDS", "CHATBOT_TURN_CAP", "CD_CAP", "REPORTED_AFTER_CLICK_MULTIPLIER",
  "PROTECTIVE_CREDIT_R", "DECAY_HALF_LIFE_DAYS", "CAMPAIGN_RISK_CAP", "EVIDENCE_FLOOR", "DEFAULT_ROLE_SENSITIVITY",
  "IGNORED_AFTER_DAYS"];     // IGNORED_AFTER_DAYS: D1's (the page says when an ignored campaign counts)
const TABLES = ["CD_POINTS", "TIER_SEVERITY", "TIER_SUSCEPTIBILITY", "ROLE_SENSITIVITY"];
function constantsNow() {
  const text = constantsPy();
  const served = Object.fromEntries([...SCALARS.map((k) => [k, scalar(text, k)]),
    ...TABLES.map((k) => [k, table(text, k)])]);
  // BANDS: (low, high, name) tuples - served as each band's lower bound by its name
  const bands = /\nBANDS = \[([^\]]*)\]/.exec(text)[1];
  served.BANDS = Object.fromEntries([...bands.matchAll(/\((\d+), \d+, "(\w+)"\)/g)].map(([, low, k]) => [k, Number(low)]));
  return served;
}

// --- learned.py, read as text ---
// a tuple or a parenthesised run of string literals: its strings, each item's literals joined
const strings = (block) => {
  const items = [];
  let item = "";
  for (const [, part, comma] of block.matchAll(/"((?:[^"\\]|\\.)*)"(\s*,)?/g)) {
    item += part;
    if (comma) {
      items.push(item);
      item = "";
    }
  }
  if (item) items.push(item);
  return items;
};
function learnedNow() {
  const text = learnedPy();
  const [, y, mo, d] = /\nDATE = date\((\d+), (\d+), (\d+)\)\n/.exec(text);
  const values = /\nVALUES = _frozen\((\{[\s\S]*?\n\})\)\n/.exec(text)[1]
    .replace(/#[^\n]*/g, "").replace(/(\d+):/g, "\"$1\":").replace(/,(\s*\})/g, "$1");
  return {
    source: strings(/\nSOURCE = \(([\s\S]*?)\)\n/.exec(text)[1]).join(""),
    date: `${y}-${mo.padStart(2, "0")}-${d.padStart(2, "0")}`,
    units: strings(/\nUNITS = \(([\s\S]*?)\)\n/.exec(text)[1]).join(""),
    caveats: strings(/\nCAVEATS = \(([\s\S]*?)\n\)\n/.exec(text)[1]),
    values: JSON.parse(values),
  };
}
// the server's defaults for the organisation's scoring (config.py), as ScoringFormula.test.jsx reads them
const defaults = () => {
  const config = read("backend", "app", "config.py");
  const [, mode] = /\n {4}HRS_AGGREGATION: str = os\.getenv\("HRS_AGGREGATION", "(\w+)"\)\n/.exec(config);
  const [, alpha] = /\n {4}HRS_BLEND_ALPHA: float = float\(os\.getenv\("HRS_BLEND_ALPHA", "([\d.]+)"\)\)\n/
    .exec(config);
  return { mode, alpha: Number(alpha) };
};
const modelNow = (extra = {}) => ({ constants: constantsNow(), ...defaults(), learned: learnedNow(), ...extra });

async function page(model = modelNow()) {
  signIn({ role: "dept_viewer", department_scope: "Finance" });         // everyone who sees People (N3125)
  const server = fakeServer({ [MODEL_READ("t1")]: { body: model } });
  render(<ScoreCalculation tenantId="t1" refreshKey={0} settings={{}} onSettings={() => {}} />);
  await screen.findByRole("heading", { level: 2, name: "The formula" });
  return server;
}
const flat = (text) => text.replace(/\s+/g, " ").trim();
const panel = (title) => screen.getByRole("heading", { level: 2, name: title }).closest(".panel");
const paragraphs = (title) => [...panel(title).querySelectorAll("p")].map((p) => flat(p.textContent));
// a product written as a difference (ScoringFormula.test.jsx's MINUS_FOR_TIMES)
const MINUS_FOR_TIMES = [/\br ?- ?w\b/, /[\w.)]-(?:peak|average)\b/];

describe("the constants it is pinned to, as constants.py has them today", () => {
  test("read as text, they are the ones the gate's worked example and this page's figures come from", () => {
    const c = constantsNow();
    expect(c.CD_POINTS).toEqual({ opened: 2, clicked: 15, dwell_over_threshold: 5, field_focus: 5, typed_no_submit: 10,
      submitted: 30, download: 15, chatbot_turn: 8, chatbot_disclosure: 15 });
    expect([c.TIER_SEVERITY, c.TIER_SUSCEPTIBILITY]).toEqual([{ 1: 1.0, 2: 1.3, 3: 1.6 }, { 1: 1.4, 2: 1.2, 3: 1.0 }]);
    expect(c.BANDS).toEqual({ Low: 0, Moderate: 25, High: 50, Critical: 75 });
    expect(Object.fromEntries(SCALARS.map((k) => [k, c[k]]))).toEqual({ DWELL_THRESHOLD_SECONDS: 10,
      CHATBOT_TURN_CAP: 30, CD_CAP: 100, REPORTED_AFTER_CLICK_MULTIPLIER: 0.4, PROTECTIVE_CREDIT_R: -10,
      DECAY_HALF_LIFE_DAYS: 180, CAMPAIGN_RISK_CAP: 100, EVIDENCE_FLOOR: 1, DEFAULT_ROLE_SENSITIVITY: 1,
      IGNORED_AFTER_DAYS: 7 });
    expect(c.ROLE_SENSITIVITY).toEqual({ Exec: 2.0, Director: 1.6, Manager: 1.3, Staff: 1.0 });
    expect(defaults()).toEqual({ mode: "blend", alpha: 0.5 });
  });
});

describe("the page, from the scoring model read", () => {
  test("is read from the organisation's address, by anyone who sees People", async () => {
    const server = await page();
    expect(server.sent(MODEL_READ("t1"))).toHaveLength(1);
  });

  test("the formula, written with x - each number today's, the organisation's mode and alpha", async () => {
    await page();
    expect(paragraphs("The formula")).toEqual([
      "Layer 1 - the depth. CD = the points of each step reached, added up, at most 100: each step counts once - a "
        + "stay only over 10 s, the chatbot's turns 8 each and together at most 30. Each step's points are in the "
        + "table below.",
      "A report. Reported without engaging: CD = 0 and r = -10 for the HRS (0 for the Susceptibility Index) - the "
        + "protective credit. Reported after engaging: CD x 0.4 - partial credit.",
      "Layer 2 - the tier. r = CD x T, T the campaign's tier weight - for the HRS Tier 1 x1, Tier 2 x1.3, Tier 3 "
        + "x1.6; for the Susceptibility Index Tier 1 x1.4, Tier 2 x1.2, Tier 3 x1. A Tier 3 campaign is weighed as "
        + "Tier 2 for a person with no manager on file. When it is added up, r counts at most 100.",
      "Layer 3 - the decay. w = 0.5^(age_days / 180), and a campaign's residual today is r x w. A campaign's age counts "
        + "from its date; a local run's from its send. average = sum(r x w) / max(sum(w), 1) - the evidence floor makes a lone, old campaign fade; peak = max(r x w); blend = alpha x "
        + "peak + (1 - alpha) x average. This organisation's HRS is the blend, alpha 0.5, from 0 to 100.",
      "The Susceptibility Index is the same average over the Susceptibility Index's r: sum(r_si x w) / max(sum(w) + "
        + "w_ignored, 1), w_ignored the weight of each campaign the person was only sent, from 7 days after its "
        + "send - it counts as 0 there, and never in the HRS. A local run completed or halted before those 7 days had passed "
        + "is not counted: its people did not have the full time to react. The organisation risk is HRS x role sensitivity - Exec x2, Director x1.6, Manager x1.3, Staff x1, "
        + "anyone else x1.",
    ]);
    for (const sign of MINUS_FOR_TIMES) expect(panel("The formula").textContent).not.toMatch(sign);
  });

  test("... as the engine applies it", () => {
    const e = engine();
    for (const rule of [
      "        add(\"dwell_over_threshold\",\n",                              // a stay ...
      "    if any(e.event_type == \"dwell\" and (e.value or 0) > C.DWELL_THRESHOLD_SECONDS\n",   // ... only over 10 s
      "        step(\"chatbot_turn\", min(earned, C.CHATBOT_TURN_CAP), f\"engaged the chatbot for {turns} turn(s)\")\n",
      "    cd = min(cd, C.CD_CAP)\n",
      "        cd = 0.0\n        reasons = [\"reported the simulation without engaging with it (protective)\"]\n",
      "        cd *= C.REPORTED_AFTER_CLICK_MULTIPLIER\n",
      "        r_sev = C.PROTECTIVE_CREDIT_R      # small negative pull on the aggregate\n",
      "        r_sus = 0.0                        # not susceptible at all\n",
      "        r_sev = cd * t_sev\n        r_sus = cd * t_sus\n",
      "        w = 0.5 ** (age_days / C.DECAY_HALF_LIFE_DAYS)\n",
      "        nr = min(cs.campaign_risk_severity, C.CAMPAIGN_RISK_CAP)\n",
      "    den_f = max(den, C.EVIDENCE_FLOOR)\n",
      "    hrs_average = max(0.0, min(num / den_f, 100.0))\n",
      "        worst = max(residuals)\n",
      "    blend = alpha * hrs_peak + (1 - alpha) * hrs_average\n",
      "        if counts:\n            den_si += w\n",                     // an ignored campaign: the SI's alone (D1)
      "    den_si_f = max(den_si, C.EVIDENCE_FLOOR)\n",
      "    susceptibility = max(0.0, min(num_sus / den_si_f, 100.0))\n",
      "org_risk=hrs * role_sensitivity",
    ]) expect(e, rule.trim()).toContain(rule);
    // a Tier 3 campaign for someone with no manager on file is weighed as Tier 2
    expect(read("backend", "app", "integrations", "recipients.py"))
      .toContain("    return 2 if tier == 3 and not employee.manager_email else tier\n");
  });

  test("the half-life of 180 days, and 90 until December 2026", async () => {
    await page();
    expect(paragraphs("The half-life")).toEqual(["A campaign's weight halves every 180 days: w is 0.5 after 180 days "
      + "and 0.25 after 360. It was 90 days until December 2026, when the team's study of the weights led to 180 (the "
      + "table below): a score rests on more evidence, and still follows a change in a person."]);
    expect(constantsPy()).toContain("\nDECAY_HALF_LIFE_DAYS = 180 ");
  });

  test("the gate's worked example (3.7 (5)), worked out from today's constants", async () => {
    await page();
    expect(paragraphs("A worked example")).toEqual([
      "A person clicks the link, stays on the page over 10 s, focuses the password field and sends the form: CD = "
        + "15 + 5 + 5 + 30 = 55.",
      "On a Tier 2 campaign: r = 55 x 1.3 = 71.5 (High); for the Susceptibility Index 55 x 1.2 = 66.0.",
      "After 180 days, one half-life: w = 0.5^(180 / 180) = 0.5, and its residual r x w = 71.5 x 0.5 = 35.75.",
      "Alone, it gives an average of 35.75 / max(0.5, 1) = 35.75 and a peak of 35.75, so the blend (alpha 0.5) gives "
        + "35.75. This organisation's HRS, the blend: 35.75, shown as 35.8 (Moderate).",
      "With an open too (+2), CD 57. On Tier 3, for a person with a manager on file: 57 x 1.6 = 91.2 (Critical). "
        + "Without a manager on file it is weighed as Tier 2: 57 x 1.3 = 74.1 (High).",
    ]);
  });

  test("... from whatever the constants are: r counted at most 100 when added up, the evidence floor, the mode, a "
    + "score on a band's bound", async () => {
    // Tier 2 at x2 and an evidence floor of 2, the average: r = 55 x 2 = 110 (Critical), added up as 100; x 0.5 = 50;
    // the average 50 / max(0.5, 2) = 25, the peak 50, the blend 0.5 x 50 + 0.5 x 25 = 37.5; the HRS, the average's
    // 25 - shown 25.0, on Moderate's lower bound; the fallback 57 x 2 = 114 (Critical)
    const now = modelNow({ mode: "average" });
    await page({ ...now, constants: { ...now.constants, TIER_SEVERITY: { ...now.constants.TIER_SEVERITY, 2: 2 },
      EVIDENCE_FLOOR: 2 } });
    expect(paragraphs("A worked example").slice(1)).toEqual([
      "On a Tier 2 campaign: r = 55 x 2 = 110 (Critical); for the Susceptibility Index 55 x 1.2 = 66.0.",
      "After 180 days, one half-life: w = 0.5^(180 / 180) = 0.5, and its residual r x w = 100 x 0.5 = 50.",
      "Alone, it gives an average of 50 / max(0.5, 2) = 25 and a peak of 50, so the blend (alpha 0.5) gives 37.5. "
        + "This organisation's HRS, the average: 25, shown as 25.0 (Moderate).",
      "With an open too (+2), CD 57. On Tier 3, for a person with a manager on file: 57 x 1.6 = 91.2 (Critical). "
        + "Without a manager on file it is weighed as Tier 2: 57 x 2 = 114 (Critical).",
    ]);
  });

  test("the bands, from their lower bounds", async () => {
    await page();
    expect(paragraphs("The bands")).toEqual(["A score's band is read from it as shown, to one decimal: 24.9 is Low, "
      + "25.0 is Moderate."]);
    expect([...panel("The bands").querySelectorAll(".ladder-caption")]
      .map((row) => [...row.children].map((part) => part.textContent)))
      .toEqual([["Low", "from 0 up to 25"], ["Moderate", "from 25 up to 50"], ["High", "from 50 up to 75"],
        ["Critical", "from 75 up to 100"]]);
  });

  test("today's weights beside the study's two learned columns and its searched formula - learned.py's values",
    async () => {
      await page();
      const weights = panel("Today's weights beside the team's study");
      const table = within(weights).getByRole("table");
      expect(within(table).getAllByRole("columnheader").map((th) => th.textContent)).toEqual(["Weight", "Today",
        "Learned: who engages next", "Learned: who gives a secret", "His searched formula"]);
      expect([...table.querySelectorAll("tbody tr")].map((tr) => [...tr.children].map((cell) => cell.textContent)))
        .toEqual([
          ["Opened the email", "2", "3.4", "34", "10"],
          ["Clicked the link", "15", "15", "56.5", "15"],
          ["Stayed on the page over 10 s", "5", "-0.1", "8.9", "10"],
          ["Focused a credential field", "5", "3.3", "2.5", "5"],
          ["Typed into a field without sending the form", "10", "-1.5", "-7", "0"],
          ["Sent the form", "30", "10.6", "30", "30"],
          ["Downloaded the attachment", "15", "9.9", "35.1", "25"],
          ["A turn with the chatbot", "8", "1.5", "6.8", "4"],
          ["Told the chatbot a secret", "15", "1.3", "-7.6", "15"],
          ["The chatbot's turns together, at most", "30", "-", "-", "30"],
          ["A report without engaging (r)", "-10", "-16.8", "-48", "0"],
          ["A report after engaging (the depth multiplied)", "x0.4", "-", "-", "x0.7"],
          ["A report after engaging (points, his model)", "-", "-13.2", "-58.2", "-"],
          ["Tier 1's weight (HRS)", "1", "1", "1", "1.4"],
          ["Tier 2's weight (HRS)", "1.3", "1.37", "1.28", "1.3"],
          ["Tier 3's weight (HRS)", "1.6", "1.48", "1.27", "1"],
          ["The peak's share (the blend's alpha; this organisation: the blend)", "0.5", "-0.48", "-0.24", "0"],
          ["The half-life (days)", "180", "730 (fixed)", "730 (fixed)", "2000"],
        ]);
      // the table scrolls in the console's own box, named by the panel's heading
      expect(table.closest("[role='region']")).toHaveAccessibleName("Today's weights beside the team's study");
    });

  test("the study's source, date and units, and each of its caveats - the plan's four among them", async () => {
    await page();
    const learned = learnedNow();
    const weights = panel("Today's weights beside the team's study");
    const day = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" })
      .format(new Date("2026-11-28T00:00:00Z"));
    expect(learned.date).toBe("2026-11-28");
    expect([...weights.querySelectorAll("p")].map((p) => flat(p.textContent))).toEqual([
      `Today's weights are the scoring engine's own, read live. The study's are frozen (${day}). ${learned.source}`,
      learned.units]);
    expect(learned.source).toMatch(/^The team's study of the weights by Saad Thibian/);
    const caveats = [...weights.querySelectorAll("li")].map((li) => li.textContent);
    expect(caveats).toEqual(learned.caveats);
    expect(caveats).toHaveLength(6);
    for (const said of ["Synthetic data: one simulated company of 12,000 people", "a fixed 730-day half-life",
      "A negative learned value means the step made that outcome less likely in the next campaign - protective",
      "A report after engaging is a multiplier today (x0.4 of the depth)", "but a number of points in his model"]) {
      expect(caveats.join(" "), said).toContain(said);
    }
  });

  test("what the steps alone do not say: typing or sending, a local run's reach, a change of the model", async () => {
    await page();
    expect(paragraphs("What the steps alone do not say")).toEqual([
      "Typing and sending are alternatives. Typing into a field without sending the form adds 10 points, sending it "
        + "30: typing counts only when the form is not sent. So once the form is sent, the Type rung of the drawer's "
        + "ladder goes dark.",
      "A local run (Simulations) sends a credential-harvest or a link-only email only: its people cannot reach the "
        + "download step (15 points) or the chatbot's (8 a turn, 15 for a secret told).",
      "A change of the scoring model (Manage, Settings, Scoring model: the average, the peak or the blend, and its "
        + "alpha) changes the HRS at the next Recompute and moves people between bands - and the remediation portal "
        + "reads a person's band rising to High or Critical as a failure, so it gives them its \"failure\" modules.",
    ]);
    // as the portal has it: no failure at another band (remediation._fresh_failure asks that first)
    const portal = read("portal", "app", "remediation.py");
    expect(portal).toContain('\n_ELEVATED = ("High", "Critical")\n');
    expect(portal).toMatch(/\n {4}scored, engaged, band = before\n {4}if user\.last_band not in _ELEVATED:\n {8}return False\n/);
    // as the engine and a local run's create have them
    expect(constantsPy()).toContain('\nSCORES_ONLY_WITHOUT = {"typed_no_submit": "submitted"}\n');
    expect(engine()).toContain('\n    if "typed_no_submit" in types and '
      + 'C.SCORES_ONLY_WITHOUT.get("typed_no_submit") not in types:\n');
    expect(read("backend", "app", "api", "sim_schemas.py"))
      .toContain("\nLOCAL_VECTORS = (\"credential_harvest\", \"link_only\")\n");
  });

  test("another organisation's mode and alpha: the formula, the example and the peak's share say it", async () => {
    await page(modelNow({ mode: "average", alpha: 0.7 }));
    expect(paragraphs("The formula")[3]).toMatch(/ This organisation's HRS is the average, from 0 to 100\.$/);
    expect(paragraphs("A worked example")[3]).toBe("Alone, it gives an average of 35.75 / max(0.5, 1) = 35.75 and a "
      + "peak of 35.75, so the blend (alpha 0.7) gives 35.75. This organisation's HRS, the average: 35.75, shown as "
      + "35.8 (Moderate).");
    const share = (title) => [...panel(title).querySelectorAll("tbody tr")].at(-2);
    expect([...share("Today's weights beside the team's study").children].slice(0, 2).map((c) => c.textContent))
      .toEqual(["The peak's share (the blend's alpha; this organisation: the average)", "0"]);
  });

  test("the peak: its share is 1", async () => {
    await page(modelNow({ mode: "peak", alpha: 0.5 }));
    expect(paragraphs("The formula")[3]).toMatch(/ This organisation's HRS is the peak, from 0 to 100\.$/);
    const row = [...panel("Today's weights beside the team's study").querySelectorAll("tbody tr")].at(-2);
    expect([...row.children].slice(0, 2).map((c) => c.textContent))
      .toEqual(["The peak's share (the blend's alpha; this organisation: the peak)", "1"]);
  });

  test("a failed read says so; so does an answer of another shape", async () => {
    signIn({});
    fakeServer({ [MODEL_READ("t1")]: [{ status: 500, body: { detail: "The server is busy." } }] });
    const { unmount } = render(<ScoreCalculation tenantId="t1" refreshKey={0} />);
    expect(screen.getByText("Loading the scoring model...")).toBeInTheDocument();
    await screen.findByText("Couldn't load the scoring model: The server is busy.");
    unmount();
    fakeServer({ [MODEL_READ("t1")]: { body: { ...modelNow(), mode: "median" } } });
    render(<ScoreCalculation tenantId="t1" refreshKey={0} />);
    await screen.findByText("Couldn't load the scoring model: The server did not answer properly (200) - try again "
      + "in a moment.");
  });
});

test("through the console: the view How this score is calculated draws the page", async () => {
  window.history.replaceState(null, "", "/");
  signIn({ role: "org_admin", tenant_id: "t1", email: "ana@example.test" });
  const NOT_HERE = { status: 500, body: { detail: "not in this test" } };
  fakeServer({ ...Object.fromEntries(["summary", "departments", "campaigns", "trend"].map(
    (p) => [`GET /api/v1/tenants/t1/dashboard/${p}`, NOT_HERE])), [MODEL_READ("t1")]: { body: modelNow() } });
  render(<App />);
  const user = userEvent.setup();
  await screen.findByRole("banner");
  await user.click(within(sections()).getByRole("link", { name: "How this score is calculated" }));
  expect(await screen.findByRole("heading", { level: 2, name: "A worked example" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("How this score is calculated");
});
