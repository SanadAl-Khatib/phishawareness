// The local runs - the backend's answers (Phase 9c, R10-a), as backend/app/api/sim_schemas.py and sim_runs.py write
// them (R1-R3's, R-e's shapes: D's log chat67_r-e.md), for the console's tests. Area R10's own test module (2.3:
// test/server.js is nobody's to edit).
// - CONTEXT: GET .../sim/context - an organisation allowed, with its profile and two events, the newest first, and the
//   people a run may have now (`per_run_cap`, F-b).
// - RUN: a new run (POST .../sim/runs) of three people of Finance, Tier 2; its later states by `ready()`, `approved()`,
//   `SENT`, `HALTED`, `COMPLETED`; RUN3: a Tier 3 run with one person who has no manager on file (N3120).
// - `draft({...})`: one DraftRow - Claude's, ready, with its preview; SIMULATED_DRAFT, REFUSED, FAILED.
// - `row(run)`: the run as GET .../sim/runs lists it; ROSTER: Manage's people (GET .../manage/employees).
// - `message(person, {...})`, MESSAGES: a sent run's messages (GET .../messages, MessageOut) - each person's own link,
//   none opened yet; `standIn(what, person)`: the route of the inbox's Open or Report (R8).
// - `traced(person, {...})`: one person's line of the trace (TracePersonOut), sent and nothing more; `trace(run,
//   people)`: GET .../trace (TraceOut) - the run's status as it was read (R9).
// - `sentence(name, values)`: a refusal of sim_runs.py's, read from the file and filled in.
import { DRAFT, backend, pyStrings } from "./aiProvider.js";
import { calculated } from "./explanation.js";

export const TID = "t1";
const S = `/api/v1/tenants/${TID}/sim`;
export const CONTEXT_READ = `GET ${S}/context`;
export const RUNS_READ = `GET ${S}/runs`;
export const CREATE = `POST ${S}/runs`;
export const RUN_READ = (id = "r1") => `GET ${S}/runs/${id}`;
export const act = (what, id = "r1") => `POST ${S}/runs/${id}/${what}`;
export const ROSTER_READ = `GET /api/v1/tenants/${TID}/manage/employees`;
export const MANAGER = { role: "operator", tenant_id: TID, email: "op@example.test" };

export const CONTEXT = {
  ticked: true,
  profile: { org_name: "Contoso", industry: "Logistics", locale: "en", sending_domain: "contoso-it.example" },
  events: [{ id: "ev1", title: "Email system move", event_date: "2027-01-04T09:30:00Z" },
    { id: "ev2", title: "Canteen refit", event_date: null }],
  per_run_cap: 10,
};
export const PEOPLE = [
  { employee_id: "e1", full_name: "Ana Lima", department: "Finance", effective_tier: 2 },
  { employee_id: "e2", full_name: "Ben Okoro", department: "Finance", effective_tier: 2 },
  { employee_id: "e3", full_name: "Cy Tran", department: "Finance", effective_tier: 2 },
];
export const RUN = {
  id: "r1", name: "Payroll check", tier: 2, vector: "credential_harvest", status: "draft", department: "Finance",
  people: PEOPLE, created_at: "2026-12-22T06:00:00Z", created_by: "op@example.test", sent_at: null, sent_by: null,
  halted_at: null, halted_by: null, completed_at: null, completed_by: null, drafting_since: null, drafts: [], kept: [],
};
export const PREVIEW = {
  full_name: "Ana Lima", sender_name: "Payroll team", sender_address: "payroll.team@contoso-it.example",
  subject: DRAFT.subject, body: { greeting: "Hello Ana,", paragraphs: DRAFT.paragraphs,
                                 button_label: DRAFT.button_label, sign_off: DRAFT.sign_off },
};
export const draft = (more = {}) => ({
  id: "d1", kind: "main", tier: 2, provider: "anthropic", status: "ready", model_asked: "claude-sonnet-5-5",
  model_served: "claude-sonnet-5-5", cost_micro_usd: 7_140, elapsed_ms: 5_200, stop_reason: "end_turn",
  refusal_category: null, error_kind: null, content: DRAFT, kept_from_at: null, created_at: "2026-12-22T06:05:00Z",
  created_by: "op@example.test", approved_at: null, approved_by: null, rescued: false, preview: PREVIEW, ...more,
});
export const APPROVAL = { status: "approved", approved_at: "2026-12-22T06:10:00Z", approved_by: "boss@example.test" };
const NOTHING = { content: null, preview: null };
export const REFUSED = draft({ id: "d-refused", status: "refused", stop_reason: "refusal", refusal_category: "cyber",
                               ...NOTHING });
export const FAILED = draft({ id: "d-failed", status: "failed", model_served: null, cost_micro_usd: 0,
                              stop_reason: null, error_kind: "network", ...NOTHING });
export const SIMULATED_DRAFT = draft({ id: "d-sim", provider: "simulated", model_asked: null, model_served: null,
                                       cost_micro_usd: 0, elapsed_ms: 3, stop_reason: null });
export const withDrafts = (...drafts) => ({ ...RUN, drafts });
export const ready = () => withDrafts(draft());
export const approved = () => withDrafts(draft(APPROVAL));
// after the send no draft has a preview (N3463), and nothing kept is on offer
export const SENT = { ...RUN, status: "running", sent_at: "2026-12-22T06:15:00Z", sent_by: "op@example.test",
                      drafts: [draft({ ...APPROVAL, preview: null })] };
export const HALTED = { ...SENT, status: "halted", halted_at: "2026-12-22T06:40:00Z", halted_by: "boss@example.test" };
export const COMPLETED = { ...SENT, status: "completed", completed_at: "2026-12-22T06:50:00Z",
                           completed_by: "op@example.test" };
export const RUN3 = { ...RUN, id: "r3", name: "From your manager", tier: 3, department: null,
  people: [{ ...PEOPLE[0], effective_tier: 3 }, { ...PEOPLE[1], effective_tier: 3 },
    { ...PEOPLE[2], effective_tier: 2 }] };
export const KEPT = [{ id: "k1", kind: "main", approved_at: "2026-12-20T15:00:00Z" },
  { id: "k2", kind: "tier2_fallback", approved_at: "2026-12-19T15:00:00Z" }];
export const row = (run) => ({ id: run.id, name: run.name, tier: run.tier, vector: run.vector, status: run.status,
                               people: run.people.length, created_at: run.created_at, sent_at: run.sent_at });

// each person's own rid, 22 characters (secrets.token_urlsafe(16)), in the link sim_runs.message_link writes
const rid = (p) => `${p.employee_id}_Rid-0123456789abcdef`.slice(0, 22);
export const linkOf = (p) => `http://127.0.0.1:8000/sim/l?rid=${rid(p)}`;
const first = (p) => p.full_name.split(" ")[0];
export const message = (p, more = {}) => ({
  id: `m-${p.employee_id}`, employee_id: p.employee_id, full_name: p.full_name, sender_name: PREVIEW.sender_name,
  sender_address: PREVIEW.sender_address, subject: PREVIEW.subject,
  body: { ...PREVIEW.body, greeting: `Hello ${first(p)},` }, link: linkOf(p), simulated: false, kept_from_at: null,
  sent_at: SENT.sent_at, opened_at: null, reported_at: null, ...more,
});
export const MESSAGES = PEOPLE.map((p) => message(p));
export const MESSAGES_READ = (id = "r1") => `GET ${S}/runs/${id}/messages`;
export const standIn = (what, p, id = "r1") => `POST ${S}/runs/${id}/messages/m-${p.employee_id}/${what}`;
export const traced = (p, more = {}) => ({
  employee_id: p.employee_id, full_name: p.full_name, sent_at: SENT.sent_at, opened_at: null, clicked_at: null,
  longest_stay_s: null, field_focus_at: null, typed_at: null, submitted_at: null, reported_at: null,
  compromise_depth: 0, penetration_ratio: 0, ...more,
});
export const TRACE_READ = (id = "r1") => `GET ${S}/runs/${id}/trace`;
export const trace = (run, people = run.people.map((p) => traced(p)), more = {}) => ({
  run_id: run.id, status: run.status, as_of: "2026-12-22T06:20:00Z", people, ...more });
// two people of one name (the demo organisation has such pairs), and Ana - a run is ordered by name, then id
export const TWINS = [PEOPLE[0], { ...PEOPLE[1], employee_id: "e7", full_name: "Dana Khalil" },
  { ...PEOPLE[2], employee_id: "e8", full_name: "Dana Khalil" }];
// a sent run's inbox, trace and calculation with nobody in them - for a test of the rest of its page; a draft's: once it
// is sent
export const nobodyIn = (run) => ({ ...calculated(run, []), [MESSAGES_READ(run.id)]: { body: [] },
  [TRACE_READ(run.id)]: { body: trace(run, [], run.sent_at ? {} : { status: "running" }) } });

const person = (id, full_name, department, more = {}) => ({ id, full_name, department, job_title: "Clerk",
  email: `${id}@contoso.example`, manager_email: null, seniority_level: "Staff", active: true, ...more });
export const ROSTER = [person("e2", "Ben Okoro", "Finance"), person("e1", "Ana Lima", "Finance"),
  person("e3", "Cy Tran", "Finance"), person("e4", "Dee Park", "Operations"),
  person("e5", "Eli Stone", "Operations", { active: false }), person("e6", "Flo Reyes", "Sales", { active: false })];

export function sentence(name, values = {}) {
  return pyStrings(backend("api", "sim_runs.py"), name)
    .replace(/\{(\w+)\}/g, (whole, key) => (key in values ? values[key] : whole));
}
export const refusal = (status, name, values) => ({ status, body: { detail: sentence(name, values) } });
