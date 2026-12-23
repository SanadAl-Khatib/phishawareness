// Phase 9c, Doc4a (the gate's 3.8; decisions 10 (1), 19, 33 (1), 41, 43, 45, 46; CP-17, CP-19, SR-11, SR-18): the
// administrators' guide has a section on the AI provider page, one on the local runs and one on going back to an earlier
// version, and its menu, its roles and its scoring part say what Phase 9c added. Held here to the code: the page's own
// labels and bounds, the switch's words, the run's limits, the beacon's rule for a credential field, the revisions of
// the way back. The guide is read as a file, its lines joined.
import { readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";

const GUIDE = "docs/Administration.md";
const PROVIDER = "backend/app/ai/provider.py";
const RUNS = "backend/app/api/sim_runs.py";
const VIEW = "frontend/src/components/AIProvider.jsx";
const ai = () => part(GUIDE, "## AI provider: Claude for the local runs");
const sims = () => part(GUIDE, "## Simulations: local runs");
const back = () => part(GUIDE, "### Going back to an earlier version");

test("the AI provider's section names the page's own buttons and fields", () => {
  const text = ai();
  const view = flat(read(VIEW).replace(/^\s*\/\/.*$/gm, ""));          // what is drawn, not the comments
  for (const label of ["Claude API key", "Save", "Test", "Sample draft", "Remove the key", "People in a run",
    "Drafts a day", "Dollars a day"]) {
    expect(view, label).toContain(label);
    expect(text, label).toContain(`**${label}**`);
  }
  for (const [, name] of one(PROVIDER, /^MODELS = \(([\s\S]*?)\)\)/m).matchAll(/"(Claude [^"]+)"/g)) {
    expect(text, name).toContain(name);
  }
  expect(text).toContain("`sk-ant-api` and two digits, or with `sk-ant-usr-`");
  // a text field drawn as dots (hooks.js STORED_SECRET), so no browser offers to save the key - and what that costs
  expect(text).toMatch(/shows dots, but it is a text field: Edge and Brave did not offer to save the key/);
  expect(text).toMatch(/A screen reader reads aloud what you type there/);
  expect(read("frontend/src/hooks.js")).toContain('export const STORED_SECRET = { type: "text", autoComplete: "off"');
  expect(view).toMatch(/ref=\{keyField\} className="input mono" \{\.\.\.STORED_SECRET\}/);
});

test("... the caps' bounds and first values, the UTC day, and what stops the calls", () => {
  const text = ai();
  const bounds = one(PROVIDER, /\nBOUNDS = \{([\s\S]*?)\}/);
  const start = (name) => one("backend/app/db/models.py",
    new RegExp(`${name}: [^=]*= mapped_column\\(Integer, nullable=False, default=(\\d+)`));
  const dollars = (cents) => `$${(Number(cents) / 100).toFixed(2)}`;
  expect(bounds).toContain('"per_run_cap": (1, PER_RUN_CEILING)');
  expect(text).toContain(`1 to ${number(PROVIDER, "PER_RUN_CEILING")} (${start("per_run_cap")} on a new install)`);
  const [, few, many] = bounds.match(/"daily_draft_cap": \((\d+), (\d+)\)/);
  expect(text).toContain(`${few} to ${many} (${start("daily_draft_cap")})`);
  const [, low, high] = bounds.match(/"daily_cost_cap_cents": \((\d+), (\d+)\)/);
  expect(text).toContain(`${dollars(low)} to ${dollars(high)} (${dollars(start("daily_cost_cap_cents"))})`);
  expect(text).toContain("midnight UTC");
  expect(number("backend/app/ai/breaker.py", "AFTER")).toBe(3);
  expect(text).toMatch(/[Tt]hree failures in a row stop every call for five minutes/);
  const off = words("backend/app/config.py", "SWITCH_OFF").filter((word) => word !== "off");
  expect(text).toContain(`\`AI_DRAFTS=off\` (or ${off.map((word) => `\`${word}\``).sort().join(", ")})`);
  expect(text).toMatch(/Any other value is taken as off/);
  // the headers the SDK would add to every request: no call is made while they are set (annex row D14)
  expect(text).toContain(`\`${one("backend/app/ai/client.py", /\nCUSTOM_HEADERS = "(\w+)"/)}\` in the server's environment stops every call`);
  expect(read("docker-compose.yml")).toMatch(/^ {6}AI_DRAFTS: /m);
  expect(text).toContain("in `backend/.env`, or for Docker in the `.env` beside `docker-compose.yml`");
});

test("the local runs' section: who, how many, whom, the two vectors, and what the server refuses", () => {
  const text = sims();
  expect(text).toContain(`at most ${number(RUNS, "MAX_PEOPLE")}`);
  for (const domain of words(RUNS, "RESERVED_DOMAINS")) expect(text, domain).toContain(`\`${domain}\``);
  expect(words("backend/app/api/sim_schemas.py", "LOCAL_VECTORS")).toEqual(["credential_harvest", "link_only"]);
  expect(text).toContain("**Credential harvest**");
  expect(text).toContain("**Link only**");
  expect(text).toContain(`"${one("backend/app/ai/simulated.py", /^LABEL = "([^"]+)"/m)}"`);
  expect(text).toMatch(/A run is sent once/);
  // the roles: the managers, as sim_runs._MANAGERS has them
  expect(read(RUNS)).toContain('_MANAGERS = require_roles("org_admin", "operator")');
  const roles = part(GUIDE, "### Roles at a glance");
  expect(roles).toMatch(/\| AI provider \(the Claude key[^|]*\| Yes \| - \| - \| - \|/);
  expect(roles).toMatch(/\| Local runs \(Simulations\)[^|]*\| Yes \| Yes \| Yes \| - \|/);
});

test("... and its steps name the page's own buttons and vectors, and who is on the audit log for an open or a report", () => {
  const text = sims();
  const parts = (name) => flat(read(`frontend/src/components/simulations/${name}`).replace(/^\s*\/\/.*$/gm, ""));
  for (const [file, label] of [["DraftStep.jsx", "Draft with Claude"], ["DraftCard.jsx", "Approve this draft"],
    ["RunHead.jsx", "Halt"], ["RunHead.jsx", "Complete"]]) {
    expect(parts(file), `${file}: ${label}`).toContain(`"${label}"`);
    expect(text, label).toContain(`**${label}**`);
  }
  const vectors = one("frontend/src/components/simulations/run.js", /\nexport const VECTORS = \{([^}]*)\}/);
  expect([...vectors.matchAll(/(\w+): "([^"]+)"/g)].map((found) => found[2])).toEqual(["Credential harvest", "Link only"]);
  // each open and report writes the signed-in person's own row (sim_runs._stand_in)
  expect(read(RUNS)).toContain('_audit(db, tenant_id, user.email, action,');
  expect(text).toMatch(/the audit log names you/);
});

test("... what counts as a credential field is beacon.js's own rule, not a password field alone", () => {
  const rule = one("instrumentation/beacon.js", /return \/([a-z|]+)\/\.test\(hint\);/).split("|");
  expect(sims()).toContain(`(${rule.slice(0, -1).join(", ")} or ${rule.at(-1)})`);
  expect(sims()).toContain(`above ${number("backend/app/scoring/constants.py", "DWELL_THRESHOLD_SECONDS")} seconds`);
  // both fields of the landing page are such fields
  const fields = [...read("backend/app/static/sim_landing.html").matchAll(/<input id="(\w+)"/g)].map((f) => f[1]);
  expect(fields).toHaveLength(2);
  for (const id of fields) expect(id).toMatch(new RegExp(rule.join("|")));
});

test("... a browser that stops the page's script: what is missing, that nothing says so, and what is recorded all the same", () => {
  const points = one("backend/app/scoring/constants.py", /\nCD_POINTS = \{([\s\S]*?)\n\}/);
  const of = (name) => Number(points.match(new RegExp(`"${name}": (\\d+)`))[1]);
  const all = of("opened") + of("clicked") + of("dwell_over_threshold") + of("field_focus") + of("submitted");
  const left = all - of("dwell_over_threshold") - of("field_focus");
  expect(sims()).toContain(`a depth of ${left} instead of ${all}`);
  expect(sims()).toMatch(/nothing on the screen says so/);
  // the click and the form are the route's own, whatever the browser lets run
  expect(read("backend/app/api/sim_landing.py")).toContain('[{"type": "clicked"}]');
  expect(read("backend/app/api/sim_landing.py")).toContain('[{"type": "submitted"}]');
  expect(sims()).toContain("the page holds its script itself");
  expect(read("backend/app/static/sim_landing.html")).not.toMatch(/<script[^>]*\bsrc=/);
});

test("... where a run works: this computer alone, the console on localhost; the demo's files are there", () => {
  const text = sims();
  expect(text).toContain("`http://localhost:5173`");
  expect(text).toMatch(/not in the Docker setup and not behind a reverse proxy/);
  for (const file of ["Start-Demo.bat", "Keep-Demo.bat", "Reset-Demo.bat"]) {
    expect(isThere(file), file).toBe(true);
    expect(text, file).toContain(`\`${file}\``);
  }
  expect(text).toContain(`\`demo/${one("backend/scripts/demo_seed.py", /\nDEMO_DB_NAME = "([^"]+)"/)}\``);
});

test("every copy of the database holds the key: said where the key is and where the way back is", () => {
  for (const text of [ai(), back()]) expect(text).toMatch(/copy of the database[^.]*holds? the Claude key/i);
});

test("going back: the revision named is the last one before Phase 9c's, whose migrations it undoes", () => {
  const text = back();
  const versions = "backend/migrations/versions";
  const files = readdirSync(join(process.cwd(), "..", ...versions.split("/"))).filter((name) => name.endsWith(".py"));
  const from = one(GUIDE, /alembic downgrade ([0-9a-f]{12})/);
  const next = files.filter((name) => read(`${versions}/${name}`)
    .match(new RegExp(`^down_revision[^=]*= ["']${from}["']`, "m")));
  expect(next).toHaveLength(1);                                    // the AI provider's tables, the first of 9c
  expect(read(`${versions}/${next[0]}`)).toMatch(/create_table\(\s*"ai_provider"/);
  expect(text).toContain("USE_ALEMBIC=1");
  expect(text).toContain(`phishawareness.db.pre-${from}.bak`);     // what a refused start of the old version leaves
  // the local runs' links are cleared by the downgrade
  const runs = files.find((name) => /local_runs\.py$/.test(name));
  expect(read(`${versions}/${runs}`)).toContain("UPDATE campaign_targets SET gophish_rid = NULL");
  expect(text).toMatch(/links of the local runs record nothing/);
});

test("the menu lists the three new pages, and the scoring part warns of a changed model", () => {
  const layout = part(GUIDE, "## The console's layout");
  const pages = one("frontend/src/App.jsx", /\nconst PAGES = \{([\s\S]*?)\n\};/);
  for (const name of ["How this score is calculated", "Simulations", "AI provider"]) {
    expect(pages).toContain(`name: "${name}"`);
    expect(layout, name).toContain(`**${name}**`);
  }
  expect(part(GUIDE, "## Score calibration")).toMatch(/before or during a demonstration/);
});

test("the beacon's own README says when the stay and the typing are told, and what a local run does with it", () => {
  const readme = flat(read("instrumentation/README.md"));
  const passes = number("instrumentation/beacon.js", "var PASSES_SECONDS");
  expect(readme).toContain(`the page has been shown for more than ${passes} s, and again each time it is hidden or left`);
  expect(readme).not.toContain("page unload / tab hidden");
  expect(readme).toContain("the seconds the page was shown");
  expect(readme).toMatch(/A local run \(Phase 9c\) needs none of the steps below/);
  expect(readme).toContain("`backend/app/static/beacon.js`");
  expect(readme).toContain("the backend serves its own landing page with the script inside it");
  expect(readme).toMatch(/A browser that blocks trackers can stop this script/);
  expect(read("backend/app/static/beacon.js")).toBe(read("instrumentation/beacon.js"));
});

test("no long dash came in", () => {
  expect([ai(), sims(), back()].join(" ")).not.toContain("\u2014");
});
