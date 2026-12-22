// Phase 9c, Doc3 (decision 48 (1); TR-20, TR-29): the README said that the console "never composes, clones, sends, or
// stores a lure", and main.py, constants.py, Manage's package, the integrations guide, the GoPhish runbook, the
// evaluation plan and the tier definitions said the same in their own words. A local run composes, keeps and delivers
// one. Each now says what the platform does and where it stops. Held here: the old sentences are gone from all of
// them; the README's limits are the code's; the settings' lines in the two .env.example files are what the code - and
// docker-compose.yml - does with them.
import { expect, test } from "vitest";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";

const RUNS = "backend/app/api/sim_runs.py";
const README = "README.md";
const SCHEMAS = "backend/app/api/schemas.py";
// an .env.example, each line's leading "#" taken off and the lines joined
const comments = (path) => flat(read(path).replace(/^#/gm, ""));
// one bullet of a document, from its bold name to the next bullet at the margin
const bulletOf = (path, name) => flat(one(path, new RegExp(`\\n(- \\*\\*${name}[\\s\\S]*?)\\n(?:- \\*\\*|## )`)));

test("no statement says any more that nothing here writes a lure", () => {
  const OLD = [
    [README, /never manufactures the attack|composes, clones, sends, or stores a lure/],
    ["backend/app/main.py", /does not generate lures/],
    ["backend/app/scoring/constants.py", /this entire codebase|NOT generate lures/],
    ["backend/app/api/manage/__init__.py", /Nothing here sends mail, generates lures/],
    ["docs/INTEGRATIONS_GUIDE.md", /it does not compose lures/],
    ["docs/GoPhish_Runbook.md", /^# [^#]*?This platform is the \*\*measurement layer\*\*\. GoPhish/],
    ["docs/Evaluation.md", /covers the \*\*measurement layer\*\* built here/],
    ["docs/lure_tier_definitions.md", /the platform does not generate|never generates or rates the lure/],
  ];
  for (const [path, old] of OLD) {
    const text = flat(read(path));
    expect(text, path).not.toMatch(old);
    expect(text, path).toMatch(/local runs?\b/);                 // ... and each names what does
  }
});

test("the README says the two ways, and the limits of a local run are the code's", () => {
  const scope = part(README, "## Scope & the safety boundary");
  expect(scope).toContain("**Real mailboxes: only through GoPhish.**");
  expect(scope).toContain(`at most ${number(RUNS, "MAX_PEOPLE")} active people`);
  for (const domain of words(RUNS, "RESERVED_DOMAINS")) expect(scope, domain).toContain(`\`${domain}\``);
  expect(scope).toContain("`AI_DRAFTS=off`");
  expect(scope).toContain("(`SECURITY.md`, section 5)");
  expect(read("SECURITY.md")).toContain("\n## 5. ");
  expect(part(README, "## What's built")).toMatch(/\| Local runs \(Phase 9c\) \|[^|]*Claude[^|]*`Start-Demo\.bat`[^|]*\| Prototype \|/);
  expect(isThere("Start-Demo.bat")).toBe(true);
});

// H-c, the final review's CC-1: "nothing a target types is kept ... enforced in code" was not so for a script of
// somebody's own: the events endpoint stores its event_metadata as given. What our own pages and ways in send and keep
// is code; what such a script attaches is its author's to answer for, but for the names that are refused
test("what a target types: what our own ways in keep is code, and what a script of one's own attaches is said", () => {
  const scope = part(README, "## Scope & the safety boundary");
  expect(scope).not.toContain("Nothing a target types is kept");
  expect(scope).toContain("**What a target types is not sent by our pages, nor kept.**");
  // each way in of ours keeps where an event came from, and nothing else beside its kind, time and seconds
  expect(read("backend/app/integrations/recipients.py")).toContain('event_metadata={"source": source}))');
  const kept = one("backend/app/integrations/gophish_webhook.py", /event_metadata=(\{[^}]*\})/);
  expect([...kept.matchAll(/"(\w+)":/g)].map((key) => key[1])).toEqual(["source", "gophish_rid", "gophish_event"]);
  const synced = one("backend/app/integrations/gophish_sync.py", /event_metadata=(\{[^}]*\})/);
  expect([...synced.matchAll(/"(\w+)":/g)].map((key) => key[1]))
    .toEqual(["source", "ingest", "gophish_campaign", "gophish_event"]);
  expect(scope).toContain("The beacon, GoPhish's webhook and sync, and a local run keep that, and where it came from.");
  // our form has no named field, so it is sent empty
  for (const page of ["backend/app/static/sim_landing.html", "instrumentation/example_landing.html"]) {
    expect(read(page), page).not.toMatch(/<input[^>]*\bname=/);
  }
  expect(scope).toContain("the form is sent empty");
  // a script of one's own: the endpoint keeps what it attaches, but for the names refused
  expect(read("backend/app/api/routes.py")).toContain("event_metadata=ev.event_metadata");
  const refused = words(SCHEMAS, "_FORBIDDEN_KEYS");
  for (const name of ["password", "otp", "token"]) {
    expect(refused).toContain(name);
    expect(scope, name).toContain(`\`${name}\``);
  }
  const guide = part("docs/GoPhish_Integration.md", "## 6. ");
  expect(guide).not.toContain("no free-text content is accepted");
  for (const [text, where] of [[scope, README], [guide, "the guide"], [bulletOf("SECURITY.md", "Validation:"), "SECURITY.md"]]) {
    expect(text, where).toMatch(/name is or holds a credential's word \([^)]*\)(?: is refused)?, however deep it stands/);
    expect(text, where).toMatch(/under (?:any )?other names? (?:is|are) kept as sent/);
    expect(text, where).toMatch(/must (?:never send anything|send nothing) a person typed/);
  }
});

// ... and the author of such a script can work with what the three say (N3712): which names are refused, harmless ones too,
// and how much is read - the rule of schemas.py since 617aea8
test("a script's own data: the names refused and how much of it is read, as the endpoint takes them", () => {
  const rule = (name) => one(SCHEMAS, new RegExp(`\\ndef ${name}\\(([\\s\\S]*?)\\n\\n\\n`));
  // "is or holds": a name's own words, and the long ones anywhere in it ...
  expect(rule("_credential_word")).toContain('\n    held = [w for w in sorted(_FORBIDDEN_KEYS) if f"_{w}_" in words] '
    + "or _ANYWHERE.findall(name.lower())\n    return held[0] if held else None");
  // ... "however deep it stands": of every name, down to the bounds, past which nothing passes unread
  expect(one(SCHEMAS, /\n {4}def _no_credentials\(([\s\S]*?)\n\n\n/)).toMatch(/\n {8}for name in _names_in\(v or \{\}\):\n {12}if word := _credential_word\(name\):\n {16}raise ValueError\(/);
  const names = rule("_names_in");
  expect(names).toContain("\n    for _ in range(METADATA_LEVELS):\n        items += sum(map(len, level))\n"
    + "        if items > METADATA_ITEMS:\n            raise ValueError(METADATA_TOO_MUCH)\n");
  // ... and each name to a length of its own, before the rule above sees it (N3667)
  expect(names).toContain("\n                if len(name) > METADATA_NAME:\n                    raise ValueError(METADATA_TOO_MUCH)\n"
    + "                yield name\n");
  expect(names).toMatch(/\n {4}if level:\n {8}raise ValueError\(METADATA_TOO_MUCH\)$/);
  const most = new RegExp(`[Mm]ore than ${number(SCHEMAS, "METADATA_LEVELS")} levels deep.{0,50} more than `
    + `${number(SCHEMAS, "METADATA_ITEMS")} names and list entries, or with a name longer than `
    + `${number(SCHEMAS, "METADATA_NAME")} characters, is refused`);
  // the names given as examples, each refused by the endpoint's own test for the word it holds
  const tried = read("backend/app/tests/test_event_metadata_names.py");
  const examples = { user_password: "password", smsOTP: "otp", token_count: "token", card_id: "card" };
  for (const [text, where] of [[part(README, "## Scope & the safety boundary"), README],
    [part("docs/GoPhish_Integration.md", "## 6. "), "the guide"], [bulletOf("SECURITY.md", "Validation:"), "SECURITY.md"]]) {
    for (const [name, word] of Object.entries(examples)) {
      expect(text, where).toContain(`\`${name}\``);
      expect(words(SCHEMAS, "_FORBIDDEN_KEYS")).toContain(word);
      expect(tried).toContain(`("${name}", "${word}")`);
    }
    expect(text, where).toMatch(/harmless names/);
    expect(text, where).toMatch(most);
  }
});

test("... and its safety properties are true of the schema: secrets there are, a column for what a target types is not", () => {
  const scope = part(README, "## Scope & the safety boundary");
  expect(read("backend/app/db/models.py")).toMatch(/password_hash: Mapped/);
  expect(scope).not.toContain("no password/secret column anywhere in the schema");
  // an event's columns: a number, a yes or no, a time, and the metadata (the test above)
  const event = one("backend/app/db/models.py", /\nclass InteractionEvent\(Base\):([\s\S]*?)\nclass /);
  expect([...event.matchAll(/^ {4}(\w+): Mapped.*= mapped_column/gm)].map((column) => column[1])).toEqual(["id", "tenant_id",
    "campaign_id", "employee_id", "event_type", "value", "breached", "occurred_at", "event_metadata"]);
  // no page of this repository checks a typed password against a breach list
  for (const page of ["instrumentation/beacon.js", "instrumentation/example_landing.html",
    "backend/app/static/beacon.js", "backend/app/static/sim_landing.html"]) {
    expect(read(page), page).not.toMatch(/pwnedpasswords|crypto\.subtle/);
  }
  expect(scope).toContain("no page in this repository makes that check");
  // SECURITY.md's own sentence promised more than the event path's columns and the refused names give
  const boundaries = part("SECURITY.md", "## 2. Trust boundaries");
  expect(boundaries).not.toMatch(/never stores credentials|credential-shaped/);
  expect(boundaries).toContain("no password or secret column on the event path");
  // ... nor do the two docstrings that say what `breached` is
  for (const file of ["backend/app/db/models.py", "backend/app/scoring/engine.py"]) {
    expect(flat(read(file)), file).not.toMatch(/in-browser HIBP/);
    expect(flat(read(file)), file).toMatch(/no page (?:of|in) this repository (?:makes|asks)/);
  }
  // ... nor the comments where an event comes in: they named an HIBP result that nothing here works out
  for (const file of ["backend/app/api/schemas.py", "backend/app/integrations/gophish_webhook.py"]) {
    expect(read(file), file).toMatch(/\n +breached(?:: Optional\[bool\] = None|=None,) +# [^\n]*leak/);
    expect(read(file), file).not.toMatch(/HIBP/);
  }
});

// I-a, the last check's critic-3: SECURITY.md said that the ingestion endpoints refuse a field with a credential's name, and
// the README that a CSV column with one is refused. Beside an event's own fields, and in a CSV column that only holds such a
// word, it is dropped and the answer is a 200: whoever wrote the script would never learn that it sends passwords. Each way in
// is held here as the code has it; test_event_metadata_names.py sends each of them
test("a field with a credential's name: which way in refuses it, and which drops it without a word", () => {
  const boundaries = part("SECURITY.md", "## 2. Trust boundaries");
  const scope = part(README, "## Scope & the safety boundary");
  const guide = part("docs/GoPhish_Integration.md", "## 6. ");
  expect(boundaries).not.toMatch(/ingestion endpoints refuse a field/);
  expect(scope).not.toMatch(/A CSV column with a credential's name is refused/);
  expect(bulletOf("SECURITY.md", "Inbound ingestion:")).not.toMatch(/reject credential-shaped fields/);
  // the events API: the event and the list of events take any field and keep those they know, which the guide names
  const fields = [...one(SCHEMAS, /\nclass EventIn\(BaseModel\):([\s\S]*?)\n\n/).matchAll(/^ {4}(\w+): /gm)].map((field) => field[1]);
  const own = fields.filter((field) => field !== "event_metadata").map((field) => `\`${field}\``);
  expect(guide).toContain(`a field that is none of the event's own (${own.join(", ")})`);
  for (const model of ["EventIn", "EventBatchIn"]) {
    expect(one(SCHEMAS, new RegExp(`\\nclass ${model}\\(BaseModel\\):([\\s\\S]*?)\\n\\n\\n`)), model).not.toMatch(/model_config|extra/);
  }
  expect(boundaries).toMatch(/beside an event's own fields[^;]* it is dropped[^;]*: the answer is a 200/);
  for (const [text, where] of [[scope, README], [guide, "the guide"]]) {
    expect(text, where).toMatch(/`password` too, is (?:dropped|not stored)[^.]*: the answer is (?:still )?a 200/);
  }
  // a CSV file: whole names alone
  expect(read("backend/app/api/routes.py")).toContain("\n    bad = header_lower & _FORBIDDEN_KEYS\n    if bad:\n        raise HTTPException(400,");
  for (const [text, where] of [[boundaries, "SECURITY.md"], [scope, README]]) {
    expect(text, where).toMatch(/a column of exactly (?:such a|a credential's) name \(`password`, `token`, \.\.\.\)/);
    expect(text, where).toMatch(/`user_password`[^.;]* is dropped/);
  }
  for (const name of ["password", "token"]) expect(words(SCHEMAS, "_FORBIDDEN_KEYS")).toContain(name);
  expect(words(SCHEMAS, "_FORBIDDEN_KEYS")).not.toContain("user_password");
  // the beacon: no field it does not know, on the post and on each event
  expect(read("backend/app/integrations/beacon.py").match(/\n {4}model_config = \{"extra": "forbid"\}/g)).toHaveLength(2);
  expect(boundaries).toMatch(/the landing beacon refuses a post with any field it does not know/);
});

// I-a, the last check's critic-2: "each event of the landing page" was on the audit log while each longer stay was a row of
// its own; one that only raises the row there is has none
test("the audit log of a local run: each event that is added, and no row for a longer stay in place of a shorter", () => {
  const security = flat(read("SECURITY.md"));
  expect(security).not.toMatch(/and each event of the landing page\./);
  expect(security).toContain("and each event that the landing page adds. A longer stay that only replaces a shorter one has "
    + "no row of its own.");
  // the beacon's post: a row for what was added; a stay raised is none (recipients.record_landing_events)
  expect(read("backend/app/integrations/beacon.py")).toMatch(/\n {8}if stored:\n {12}db\.add\(m\.AuditLog\(/);
  expect(read("backend/app/integrations/recipients.py")).toMatch(/and _raise_longest\([^\n]*\):\n {12}continue\n {8}db\.add\(m\.InteractionEvent\([\s\S]*?\n {8}added \+= 1\n/);
  // ... so what the beacon stores is on it: only what it cannot place is not
  expect(security).not.toContain("The beacon path deliberately writes no audit row -");
  expect(security).toContain("The beacon path deliberately writes no audit row for them -");
});

// H-c, the final review's CC-2: both said that a local run's draft is the only phishing email the platform writes. The AI
// provider page's Sample draft writes one too
test("the two places an email is written: a local run's draft, and the sample the super administrator can ask for", () => {
  const routes = read("backend/app/api/routes_ai_provider.py");
  expect(routes).toContain('@router.post("/sample", response_model=a.AISampleOut');
  // kept nowhere: the route adds no draft and no message, and its audit row holds no text of it
  const sample = one("backend/app/api/routes_ai_provider.py", /\ndef sample_draft\(([\s\S]*)/);
  expect(sample).not.toMatch(/AIDraft|SimMessage|db\.add|insert\(/);
  for (const model of ["AIDraft", "SimMessage"]) {                 // ... by the models' own names (the last check's critic-4)
    expect(read("backend/app/db/models.py")).toContain(`\nclass ${model}(Base):`);
  }
  expect(one("backend/app/api/routes_ai_provider.py", /"ai_sample_drafted", (\{[^}]*\})/)).not.toMatch(/content|subject|body/);
  expect(read("backend/app/ai/smoke.py")).toContain('org_name="Example Training Organisation"');
  expect(read("frontend/src/components/AIProvider.jsx")).toContain('"Sample draft"');
  for (const path of ["docs/INTEGRATIONS_GUIDE.md", "docs/lure_tier_definitions.md"]) {
    const text = flat(read(path));
    expect(text, path).toMatch(/writes (?:a phishing email|lure text) in two places/);
    expect(text, path).toMatch(/\*\*Sample draft\*\*[^.]*AI provider page[^.]*made-up organisation[^.]*shown once[^.]*never kept/);
    expect(text, path).not.toMatch(/The one phishing email|in one place/);
  }
});

test("the tier definitions and the prompt name each other", () => {
  expect(read("backend/app/ai/prompt.py")).toContain("docs/lure_tier_definitions.md");
  expect(read("docs/lure_tier_definitions.md")).toContain("`backend/app/ai/prompt.py`");
});

test("backend/.env.example: AI_DRAFTS and SIM_LANDING_BASE, as config.py and sim_runs.py take them", () => {
  const example = read("backend/.env.example");
  const said = comments("backend/.env.example");
  expect(example).toMatch(/^# AI_DRAFTS=on$/m);
  const config = "backend/app/config.py";
  const on = words(config, "SWITCH_ON").filter(Boolean);
  const off = words(config, "SWITCH_OFF");
  expect([on.sort(), off.sort()]).toEqual([["1", "on", "true", "yes"], ["0", "false", "no", "off"]]);
  expect(said).toContain("off (or 0 / false / no) = no call at all; unset, or on / 1 / true / yes = calls are allowed; "
    + "ANY OTHER value is taken as off");
  const base = one(RUNS, /\nLANDING_DEFAULT = "([^"]+)"/);
  expect(example).toMatch(new RegExp(`^# SIM_LANDING_BASE=${base.replaceAll(".", "\\.")}$`, "m"));
  // every SIM_ setting of the code has its line
  const settings = [...read(config).matchAll(/^ {4}(SIM_\w+|AI_\w+): [^=]*= os\.getenv/gm)].map((found) => found[1]);
  expect(settings).toEqual(["SIM_LANDING_BASE", "AI_DRAFTS"]);
  // the key is never a setting
  expect(example).not.toMatch(/ANTHROPIC_|sk-ant/);
});

test("the root .env.example: AI_DRAFTS, which docker-compose.yml passes on - and no SIM_LANDING_BASE, which it does not", () => {
  const example = read(".env.example");
  const said = comments(".env.example");
  const compose = read("docker-compose.yml");
  // passed as set; not set, the container gets it empty - which is on, as unset is (config.SWITCH_ON holds "")
  expect(compose).toMatch(/^ {6}AI_DRAFTS: \$\{AI_DRAFTS:-\}$/m);
  expect(words("backend/app/config.py", "SWITCH_ON")).toContain("");
  expect(example).toMatch(/^# AI_DRAFTS=on$/m);
  expect(said).toContain("off (or 0 / false / no) = no call at all; unset, or on / 1 / true / yes = calls are allowed; "
    + "ANY OTHER value is taken as off");
  // a local run cannot be followed in the container, so its link's address is no setting there
  expect(compose).not.toMatch(/^ +SIM_LANDING_BASE:/m);
  expect(example).not.toMatch(/^#? ?SIM_LANDING_BASE=/m);
  expect(said).toContain("Local runs are not for compose");
});

test("what was written new holds no long dash", () => {
  for (const text of [part(README, "## Scope & the safety boundary"), part(README, "## What's built"),
    read("backend/app/main.py").slice(0, 900), read("backend/app/scoring/constants.py").slice(0, 1500),
    comments(".env.example")]) {
    expect(text).not.toContain("\u2014");
  }
});
