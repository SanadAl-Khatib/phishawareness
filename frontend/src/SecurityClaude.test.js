// Phase 9c, Doc2 (decision 40; CP-26, SR-18): SECURITY.md says what Claude and the local runs add - who may save the key
// and how it is kept, where the calls go, what is sent to Anthropic and what never is, what stops it, whom a run
// reaches, where its landing page answers, and what remains. Held here to the code: OUR side alone - the fields sent
// and never sent, the off switches, the address, the numbers, the forms, the cookies. How long Anthropic keeps what it
// is sent is Anthropic's own word (read on its pages on the date the document gives), so its figures are not held.
import { expect, test } from "vitest";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";

const DOC = "SECURITY.md";
const PROVIDER = "backend/app/ai/provider.py";
const PROMPT = "backend/app/ai/prompt.py";
const RUNS = "backend/app/api/sim_runs.py";
const LANDING = "backend/app/api/sim_landing.py";
const MODELS = "backend/app/db/models.py";
// one bullet of a section, from its bold name to the next bullet at the margin
const bullet = (name) => {
  const text = read(DOC);
  const at = text.indexOf(`\n- **${name}`);
  expect(at, name).toBeGreaterThan(-1);
  const rest = text.slice(at + 1);
  const next = rest.slice(1).search(/\n(?:- \*\*|## )/);
  return flat(rest.slice(0, next + 1));
};
const claude = () => bullet("Claude, the AI provider (Phase 9c):");
const runs = () => bullet("Local runs (Phase 9c):");
const remains = () => bullet("Claude and the local runs - what remains (Phase 9c).");

test("the key: the super administrator's, coded, write-only, encrypted, one read - in the two forms accepted", () => {
  const text = claude();
  expect(read("backend/app/api/routes_ai_provider.py")).toContain('APIRouter(prefix="/api/v1/ai-provider"');
  expect(text).toContain("`/api/v1/ai-provider`");
  expect(isThere("backend/app/ai/client.py") && read(MODELS).includes("\nclass AIKeySecret(EncryptedSecret):")).toBe(true);
  expect(text).toContain("`models.AIKeySecret`");
  const form = one(PROVIDER, /\nKEY_FORM = re\.compile\(r"([^"]+)"\)/);
  expect(form).toBe("sk-ant-(?:api[0-9]{2}|usr)-[A-Za-z0-9_-]{80,300}");
  expect(text).toContain("`sk-ant-api`, two digits and a dash, or `sk-ant-usr-`, then 80 to 300 letters, digits, dashes "
    + "or underscores");
  expect(bullet("Secrets:")).toContain("`ai_provider.api_key`");
});

test("the call: one fixed address, no redirect, the environment ignored, its deadline", () => {
  const text = claude();
  const address = one("backend/app/ai/client.py", /\nBASE_URL = "([^"]+)"/);
  expect(address).toBe("https://api.anthropic.com");
  expect(text).toContain(`\`${address}\``);
  expect(read("backend/app/ai/client.py")).toContain("\n    return anthropic.DefaultHttpxClient(follow_redirects=False)\n");
  expect(text).toContain("`ANTHROPIC_CUSTOM_HEADERS`");
  expect(text).toContain(`${number("backend/app/ai/claude.py", "DEADLINE_S")} seconds`);
});

test("the caps: a new install's, the calls in flight, the breaker, and the switch whose unknown value is off", () => {
  const text = claude();
  const drafts = one(MODELS, /daily_draft_cap: [^=]*= mapped_column\(Integer, nullable=False, default=(\d+)/);
  const cents = one(MODELS, /daily_cost_cap_cents: [^=]*= mapped_column\(Integer, nullable=False, default=(\d+)/);
  expect(text).toContain(`${drafts} drafts and ${Number(cents) / 100} US dollars a UTC day`);
  expect(words("backend/app/ai/caps.py", "CALL_SLOTS")).toHaveLength(2);
  expect(text).toContain("at most two calls at once");
  expect(number("backend/app/ai/breaker.py", "AFTER")).toBe(3);
  expect(one("backend/app/ai/breaker.py", /\nFOR = timedelta\(minutes=(\d+)\)/)).toBe("5");
  expect(text).toContain("Three failures in a row stop the calls for five minutes");
  expect(read("backend/app/config.py")).toContain('AI_DRAFTS: bool = os.getenv("AI_DRAFTS", "").strip().lower() in SWITCH_ON');
  expect(text).toMatch(/`AI_DRAFTS=off` stops every call; a value that is neither on nor off is taken as off/);
});

test("the processor note says every field that is sent, and the ones that never are", () => {
  const note = remains();
  // the data block's own keys (prompt.data_block): a field added there fails here until the note names it
  const block = one(PROMPT, /\n {4}data = \{([\s\S]*?)\n {4}\}/);
  expect([...block.matchAll(/"(\w+)":/g)].map((key) => key[1])).toEqual(["organisation", "name", "industry", "language",
    "department", "tier", "vector", "events", "title", "description", "tags", "date"]);
  expect(note).toContain("that organisation's name, industry and language");
  expect(note).toContain("the chosen events' titles, descriptions, tags and dates");
  expect(note).toContain("the tier, the attack vector and the run's department");
  // what the prompt's own module says never leaves, by the columns' names
  const never = flat(one(PROMPT, /\nWHAT NEVER LEAVES([\s\S]*?)\n"""/));
  for (const [column, said] of [["name", "a person's name"], ["email", "email address"], ["phone", "phone"],
    ["office", "office"], ["start date", "start date"], ["projects", "projects"], ["job title", "job title"],
    ["scores", "scores"], ["key_contacts", "key contacts"], ["sending domain", "sending domain"],
    ["traced link", "traced link"]]) {
    expect(never, column).toContain(column);
    expect(note, said).toContain(said);
  }
  // no processing region is pinned (claude.draft_request)
  expect(read("backend/app/ai/claude.py")).not.toMatch(/inference_geo/);
  expect(note).toContain("pins no processing region");
});

test("... what stops it, where the policy is, the date its facts were read, and what an event's text may hold", () => {
  const note = remains();
  // the key and the tick are read again for each call; the switch once, when the backend starts (a class's own line)
  expect(note).toContain("removing the key or unticking the organisation stops it from the next call on, "
    + "`AI_DRAFTS=off` from the backend's next start.");
  expect(read("backend/app/config.py")).toMatch(/\n {4}AI_DRAFTS: bool = os\.getenv\(/);
  expect(one(PROVIDER, /\ndef drafts_on\([\s\S]*?\n {4}return (\S+)\n/)).toBe("settings.AI_DRAFTS");
  // ... as the administrators' guide has it
  expect(/`AI_DRAFTS=off` \(or [^*]*? stops every call from the next start/.test(flat(read("docs/Administration.md")))).toBe(true);
  expect(note).toContain("`https://www.anthropic.com/legal/aup`");
  expect(note).toContain("22 December 2026");
  expect(note).toMatch(/does not search an event's text for names/);
  expect(read(DOC)).not.toContain("[MANAGER");
});

test("every copy of the database holds the key, and only revoking it retires it", () => {
  const text = remains();
  expect(read("backend/app/db/migrate.py")).toContain('f"{path.name}.pre-{head}.bak"');
  expect(text).toContain("`.pre-<revision>-<time>.bak`");
  const kept = one("backend/scripts/demo_kept.py", /\nKEPT_NAME = "([^"]+)"/);
  expect(text).toContain(`\`demo/${kept}\``);
  expect(text).toMatch(/revoking it in the Claude Console is what retires it/);
  // ... and the key change re-encrypts one database of them (its steps are followed in test_key_change_with_a_demo.py)
  expect(text).toContain("A change of `ENCRYPTION_KEY` re-encrypts one database, not the demo's files: "
    + "`backend/.env.example` says what to do for those before the previous key is removed.");
  expect(flat(read("backend/.env.example"))).toContain("do this BEFORE you remove the previous key");
});

test("a local run: ten people on reserved domains, a random id, the PC alone, no console cookie", () => {
  const text = runs();
  expect(text).toContain(`at most ${number(RUNS, "MAX_PEOPLE")} active people`);
  for (const domain of words(RUNS, "RESERVED_DOMAINS")) expect(text, domain).toContain(`\`${domain}\``);
  expect(text).toContain(`${number(RUNS, "RID_BYTES") * 8} random bits`);
  expect(read(LANDING)).toContain('APIRouter(prefix="/sim"');
  expect(text).toContain("`/sim/l`");
  expect(text).toContain("`127.0.0.1` or `[::1]`, never `localhost`");
  // the page's script is in the page; what it saw goes to an address behind the same checks, then the beacon's own code
  expect(text).toContain(`\`${one(LANDING, /\nSIGNALS = "([^"]+)"/)}\``);
  expect(text).toContain("asks for no other file");
  expect(read(LANDING)).toContain("    return beacon.ingest_beacon(batch, tenant_id, db)\n");
  expect(read(LANDING)).toContain("is_loopback_host(request.client.host)");
  expect(read(LANDING)).toMatch(/SESSION_COOKIES = tuple\(/);
  expect(text).toMatch(/departmental viewer is refused/);
});

test("the trust boundaries: the run's link in the table, and the console on localhost alone", () => {
  const boundaries = part(DOC, "## 2. Trust boundaries");
  expect(boundaries).toContain("| A local run's link (`/sim/l?rid=...`, Phase 9c) |");
  expect(boundaries).toMatch(/\*\*Open the console on `localhost`, never on `127\.0\.0\.1`\*\*/);
  expect(read("Start-Demo.bat")).toContain('start "" http://localhost:5173');
  expect(bullet("Inbound ingestion:")).toContain("local run's landing page");
});

test("the deployment checklist has the outbound address, and no long dash came in", () => {
  const list = part(DOC, "## 6. Production deployment checklist");
  expect(list).toMatch(/- \[ \] Claude \(Phase 9c\)[^[]*outbound HTTPS[^[]*`api\.anthropic\.com`/);
  expect([claude(), runs(), remains()].join(" ")).not.toContain("\u2014");
});
