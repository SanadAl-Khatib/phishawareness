// Phase 9c, Doc1 (decision 16 (1)): the specification named Google Gemini as the POC's model, promised a chatbot, a
// landing-page cloner and real SMTP, and described a review gate for thousands of emails. Its sections 4, 6, 10 and 12
// and its adapters line (section 15) now say what the prototype is, and section 4 lists where it differs from sections
// 1, 3, 5, 7, 8 and 9. Held here to the code: the models, the numbers, the label, the vectors, the domains, the
// files named. The sentences themselves are not held, but for the adapters line and the chatbot's deferral. Since Phase
// 11a the seniority that the organisation risk reads is held too (section 11).
import { expect, test } from "vitest";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";

const SPEC = "docs/Capstone2_Spec.md";
const PROVIDER = "backend/app/ai/provider.py";
const MODELS = "backend/app/db/models.py";
const RUNS = "backend/app/api/sim_runs.py";
const engine = () => part(SPEC, "## 4. ");
const differs = () => part(SPEC, "### Where the prototype differs from the other sections");
const NUMBERS = { 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 10: "ten" };

test("section 4 is Claude through one package, in Gemini's place, and names the models offered", () => {
  const text = engine();
  const offered = [...one(PROVIDER, /^MODELS = \(([\s\S]*?)\)\)/m).matchAll(/"(Claude [^"]+)"/g)].map((m) => m[1]);
  expect(offered.length).toBeGreaterThan(1);
  for (const name of offered) expect(text, name).toContain(name);
  expect(text).toContain("`backend/app/ai/`");
  expect(isThere("backend/app/ai/claude.py") && isThere("backend/app/ai/simulated.py")).toBe(true);
  // the design's model and fallback are named as what they are now: replaced, and future work
  expect(text).toContain("The design named Google Gemini as the POC model.");
  expect(text).not.toMatch(/The (?:POC )?model is (?!Claude )/);
  expect(text).toContain("A local open model (Ollama) is future work.");
  expect(text).toMatch(/A key for each organisation[^.]*is future work\./);
});

test("... what it writes, what it is given and its limits are the code's numbers", () => {
  const text = engine();
  const [, low, high] = read("backend/app/ai/schema.py").match(/\nPARAGRAPHS = \((\d), (\d)\)/);
  expect(text).toContain(`${NUMBERS[low]} to ${NUMBERS[high]} paragraphs`);
  const [, few, many] = read("backend/app/ai/schema.py").match(/\nRED_FLAGS = \((\d), (\d)\)/);
  expect(text).toContain(`${NUMBERS[few]} to ${NUMBERS[many]} warning signs`);
  expect(text).toContain(`up to ${NUMBERS[number("backend/app/ai/prompt.py", "EVENTS_MAX")]} of its events`);
  expect(text).toContain(`at most ${number(PROVIDER, "PER_RUN_CEILING")} people in a run`);
  expect(number(RUNS, "MAX_PEOPLE")).toBe(number(PROVIDER, "PER_RUN_CEILING"));
  const drafts = one(MODELS, /daily_draft_cap: [^=]*= mapped_column\(Integer, nullable=False, default=(\d+)/);
  const cents = one(MODELS, /daily_cost_cap_cents: [^=]*= mapped_column\(Integer, nullable=False, default=(\d+)/);
  expect(text).toContain(`${drafts} drafts and ${Number(cents) / 100} US dollars a day`);
  expect(text).toContain("`AI_DRAFTS=off`");
});

test("... a refusal: the framing, the fallback, the stop reason first, one retry; the simulated draft is labelled", () => {
  const text = engine();
  expect(read("backend/app/ai/prompt.py")).toContain("authorised security-awareness exercise");
  expect(text).toContain("authorised, sandboxed awareness exercise");
  expect(read("backend/app/ai/claude.py")).toMatch(/\nFALLBACKS = "default"\n/);
  expect(text).toContain("server-side fallback");
  expect(number("backend/app/ai/client.py", "MAX_RETRIES")).toBe(1);
  expect(text).toContain("is sent once more; a refusal is not");
  expect(text).toContain(`"${one("backend/app/ai/simulated.py", /^LABEL = "([^"]+)"/m)}"`);
});

test("it lists where the prototype differs from sections 1, 3, 5, 7, 8 and 9", () => {
  const rows = [...read(SPEC).matchAll(/^\| (\d+)\. [^|]+\|[^|]+\|[^|]+\|$/gm)].map((row) => row[1]);
  expect(rows).toEqual(["1", "3", "5", "7", "8", "9"]);
  const text = differs();
  for (const vector of words("backend/app/api/sim_schemas.py", "LOCAL_VECTORS")) expect(text).toContain(`\`${vector}\``);
  for (const vector of ["attachment_download", "chatbot", "mixed"]) {
    expect(words("backend/app/api/sim_schemas.py", "LOCAL_VECTORS")).not.toContain(vector);
    expect(text).toContain(`\`${vector}\``);
  }
  for (const domain of words(RUNS, "RESERVED_DOMAINS")) expect(text, domain).toContain(`\`${domain}\``);
  // the page's fields have no name, so a sent form carries nothing (row 9)
  const page = read("backend/app/static/sim_landing.html");
  expect(page.match(/<input /g)).toHaveLength(2);
  expect(page).not.toMatch(/<input [^>]*\bname=/);
  expect(text).toContain("its fields have no name");
  // the inbox's open and report, each a route of its own that records it once, and the trace that reads them (row 9)
  expect(text).toContain("the inbox's open and report");
  for (const kind of ["open", "report"]) {
    expect(read(RUNS)).toContain(`@router.post("/runs/{run_id}/messages/{message_id}/${kind}"`);
  }
  expect(read(RUNS)).toContain('@router.get("/runs/{run_id}/trace"');
  // the profile and the events: the seed alone writes them (row 3)
  expect(text).toContain("`backend/scripts/demo_seed.py`");
  expect(isThere("backend/scripts/demo_seed.py")).toBe(true);
});

test("section 6 is the gate as built: one draft approved, the tick, the fixed page, Halt - the sampling is not built", () => {
  const text = part(SPEC, "## 6. Human review gate");
  expect(text).toContain("`backend/app/static/sim_landing.html`");
  expect(isThere("backend/app/static/sim_landing.html")).toBe(true);
  for (const route of ["approve", "send", "halt", "complete"]) {
    expect(read(RUNS)).toContain(`@router.post("/runs/{run_id}/${route}"`);
  }
  expect(text).toContain("A run is sent once.");
  expect(text).toMatch(/\*\*Halt\*\*[^.]*its links record nothing/);
  expect(text).toMatch(/larger campaigns[^.]*is not built/);
});

test("section 10 is marked deferred, in the decision's words; the engine still scores a chatbot's two signals", () => {
  const text = part(SPEC, "## 10. ");
  expect(text).toMatch(/^## 10\. The IT-support chatbot vector \(deferred, not built\) /);
  expect(text).toContain('"only the email generation is done by Claude api"');
  const points = one("backend/app/scoring/constants.py", /\nCD_POINTS = \{([\s\S]*?)\n\}/);
  for (const signal of ["chatbot_turn", "chatbot_disclosure"]) {
    expect(points).toContain(`"${signal}"`);
    expect(text).toContain(`\`${signal}\``);
  }
});

test("section 12 says of each guardrail whether it is built", () => {
  const lines = read(SPEC).split("\n");
  const at = lines.findIndex((line) => line.startsWith("## 12. "));
  const items = lines.slice(at).filter((line) => /^\d\. /.test(line)).slice(0, 7);
  expect(items.map((line) => line.match(/^\d\. [^().]+ \((built|partly built|not built)\)[.,]/)?.[1])).toEqual([
    "not built", "not built", "built", "built", "built", "partly built", "built"]);
  // what is encrypted, and what is not: a person's columns are plain ones
  const person = one("backend/app/db/models.py", /\nclass Employee\(Base\):([\s\S]*?)\nclass /);
  expect(person).not.toContain("EncryptedSecret");
  expect(items[5]).toContain("are not encrypted by the application");
});

test("the adapters line of section 15 names what there is", () => {
  expect(read(SPEC)).toContain("\n- Adapters: the LLM provider adapter is built (`backend/app/ai/`: Anthropic's "
    + "Claude and the labelled simulated provider). The email/SMTP adapter for simulations and the landing-page cloner "
    + "(Playwright) are not: the prototype uses the console's demo inbox and one fixed page.\n");
});

test("section 11: the organisation risk reads the seniority level, with the engine's own factors", () => {
  const factors = one("backend/app/scoring/constants.py", /\nROLE_SENSITIVITY = \{([\s\S]*?)\n\}/);
  const said = [...factors.matchAll(/"(\w+)": ([\d.]+),/g)].map(([, level, factor]) => `${level} ${factor}`).reverse();
  expect(said).toHaveLength(4);
  expect(part(SPEC, "### Dashboard overlay: Org Risk"))
    .toContain(`\`role_sensitivity\` reads the seniority level alone: ${said.join(", ")}.`);
  // ... and what a report does: with any step past opening the email it only dampens (the engine's ENGAGEMENT_EVENTS)
  expect(read("backend/app/scoring/engine.py")).toContain("engaged = any(t in C.ENGAGEMENT_EVENTS for t in types)");
  expect(part(SPEC, "### Layer 1: per-campaign Compromise Depth")).toContain("Reported with no step past opening the email "
    + "-> CD = 0 + protective credit. Reported, but also clicked or went further -> CD x 0.4");
  expect(read("backend/app/scoring/constants.py")).toContain("\nREPORTED_AFTER_CLICK_MULTIPLIER = 0.4\n");
});

test("what is not built is on the list of future work, and the sections rewritten hold no long dash", () => {
  const later = part(SPEC, "## 18. ");
  for (const words_ of ["chatbot", "A Claude key for each organisation", "Ollama", "cloner", "DNS TXT"]) {
    expect(later, words_).toContain(words_);
  }
  const rewritten = [engine(), part(SPEC, "## 6. "), part(SPEC, "## 10. "), part(SPEC, "## 12. "), later].join(" ");
  expect(flat(rewritten)).not.toContain("\u2014");
});
