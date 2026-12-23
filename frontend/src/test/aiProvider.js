// The AI provider - the backend's answers (Phase 9c, K8-a), as backend/app/api/ai_schemas.py and
// routes_ai_provider.py write them, for the console's tests. Area K's own test module (2.3: test/server.js is
// nobody's to edit).
// - STATUS: GET /api/v1/ai-provider (AIProviderOut, 5.3) with a key set and tested, two organisations ticked;
//   FRESH: the same before any save (no row: no key, no test, no saver).
// - SAMPLED: POST .../sample (AISampleOut, 5.6 with K-g's `label` - N3376) - Claude's draft, rescued by the
//   fallback; SIMULATED_SAMPLE: the simulated provider's, labelled.
// - The backend's own words, read from its files as text (the ScoringFormula.test.jsx pattern), so a test answers
//   with the sentences the server sends: `pyStrings(text, name)` joins a Python constant's string literals.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";

export const P = "/api/v1/ai-provider";
export const GET = `GET ${P}`;
export const PUT = `PUT ${P}`;
export const REMOVE = `POST ${P}/key/remove`;
export const TEST = `POST ${P}/test`;
export const SAMPLE = `POST ${P}/sample`;
export const ORGS_READ = "GET /api/v1/organisations";
export const ROOT = { role: "super_admin", tenant_id: null, email: "root@example.test" };

export const STATUS = {
  provider: "anthropic", key_set: true, key_set_at: "2026-12-20T05:00:00Z", key_set_by: "root@example.test",
  model: "claude-opus-5-5",
  models: [{ id: "claude-opus-5-5", name: "Claude Opus 5.5" }, { id: "claude-sonnet-5-5", name: "Claude Sonnet 5.5" }],
  per_run_cap: 10, daily_draft_cap: 50, daily_cost_cap_cents: 500,
  ticked: [{ id: "t1", name: "Contoso" }, { id: "t2", name: "Fabrikam" }],
  last_test: { at: "2026-12-20T05:01:00Z", ok: true, ms: 812, model: "claude-opus-5-5", status: "ok" },
  today: { day: "2026-12-20", drafts: 3, cost_micro_usd: 41_250, reserved_micro_usd: 1_003_860 },
  drafts_off: false, breaker_open: false, updated_at: "2026-12-20T05:00:00Z", updated_by: "root@example.test",
};
export const FRESH = { ...STATUS, key_set: false, key_set_at: null, key_set_by: null, ticked: [], last_test: null,
  today: { day: "2026-12-20", drafts: 0, cost_micro_usd: 0, reserved_micro_usd: 0 }, updated_at: null,
  updated_by: null };
// the super administrator's organisations (GET /api/v1/organisations, OrganisationOut)
export const ORGS = [
  { id: "t1", name: "Contoso", created_at: "2026-11-01T09:00:00Z", users: 3, invited: 0, employees: 12 },
  { id: "t2", name: "Fabrikam", created_at: "2026-11-02T09:00:00Z", users: 1, invited: 1, employees: 4 },
  { id: "t3", name: "Northwind", created_at: "2026-11-03T09:00:00Z", users: 2, invited: 0, employees: 8 },
];

export const DRAFT = { subject: "Action needed: confirm your payroll details", sender_role: "Payroll team",
  greeting: "Hello,", paragraphs: ["Our records need one more check.", "Please confirm them today."],
  button_label: "Confirm details", sign_off: "Payroll team", red_flags: ["An urgent deadline", "A generic greeting"] };
export const SAMPLED = { provider: "anthropic", model_asked: "claude-opus-5-5", model_served: "claude-opus-5",
  draft: DRAFT, usage: [{ type: "message", model: "claude-opus-5-5", input_tokens: 1200, output_tokens: 0 },
    { type: "fallback_message", model: "claude-opus-5", input_tokens: 1200, output_tokens: 640 }],
  cost_micro_usd: 26_800, ms: 14_250, stop_reason: "end_turn", refusal_category: null, error_kind: null, label: null };
export const SIMULATED_SAMPLE = { provider: "simulated", model_asked: "claude-opus-5-5", model_served: null,
  draft: { ...DRAFT, red_flags: [] }, usage: [], cost_micro_usd: 0, ms: 3, stop_reason: null, refusal_category: null,
  error_kind: null, label: "Simulated - not written by Claude" };

// --- the backend's files, read as text ---
const repo = join(process.cwd(), "..");                                    // run from frontend/
export const backend = (...path) => readFileSync(join(repo, "backend", "app", ...path), "utf-8");
// a run of Python string literals ("..." "..."), joined - `\'` and `\"` unescaped
const literals = (run) => [...run.matchAll(/"((?:[^"\\]|\\.)*)"/g)].map(([, s]) => s.replace(/\\(["'\\])/g, "$1"))
  .join("");
// NAME = ("..." "...") or NAME = "..." at a line's start: its text
export function pyStrings(text, name) {
  const found = new RegExp(`\\n${name} = \\(?((?:\\s*"(?:[^"\\\\]|\\\\.)*")+)`).exec(text);
  if (!found) throw new Error(`no string constant ${name}`);
  return literals(found[1]);
}
// errors.py: each kind's word and the sentence the console shows - `NAME = "word"` and `NAME: Kind("...", ...`
export function failureKinds() {
  const text = backend("ai", "errors.py");
  const words = Object.fromEntries([...text.matchAll(/\n([A-Z_]+) = "([a-z_]+)"/g)].map(([, n, w]) => [n, w]));
  return Object.fromEntries([...text.matchAll(/\n {4}([A-Z_]+): Kind\(((?:\s*"(?:[^"\\]|\\.)*")+),/g)]
    .map(([, name, run]) => [words[name], literals(run)]));
}
// caps.py: each refusal of the caps - `NAME: Refusal(503, "...", ...)` - its status and its sentence, by its word
export function capsRefusals() {
  const text = backend("ai", "caps.py");
  const words = {};
  for (const [, names, values] of text.matchAll(/\n([A-Z_, ]+) = \(?\s*((?:"[a-z_]+",?\s*)+)\)?/g)) {
    const keys = names.split(",").map((n) => n.trim());
    const vals = [...values.matchAll(/"([a-z_]+)"/g)].map(([, v]) => v);
    keys.forEach((k, i) => { words[k] = vals[i]; });
  }
  return Object.fromEntries([...text.matchAll(/\n {4}([A-Z_]+): Refusal\((\d+), ((?:\s*"(?:[^"\\]|\\.)*")+)\)/g)]
    .map(([, name, status, run]) => [words[name], { status: Number(status), sentence: literals(run) }]));
}
