// Phase 9c, Doc8 (decisions 26 (1), 27 (1), 28 (1); CP-10): GoPhish's "Email Sent" is a send. The GoPhish guide said it was
// ignored, and that every simulation is run by GoPhish; the specification spoke of ignored emails as if they counted in
// the HRS; nothing told what the first sync after the upgrade does to the Susceptibility Index. Held here to the code:
// the guide's table to the webhook's and the sync's own maps, the wait to constants.py, what the events API takes to
// schemas.py, the beacon's measure to beacon.js, the launch's order to gophish.py. The documents are read as files.
import { readdirSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { flat, number, one, part, read } from "./test/documents.js";

const GUIDE = "docs/GoPhish_Integration.md";
const ADMIN = "docs/Administration.md";
const WAIT = () => number("backend/app/scoring/constants.py", "IGNORED_AFTER_DAYS");
// a Python map of GoPhish's words to ours, its None as null
const map = (path, name) => Object.fromEntries([...one(path, new RegExp(`\\n${name} = \\{([\\s\\S]*?)\\n\\}`))
  .matchAll(/"([^"]+)": (?:"(\w+)"|None)/g)].map(([, theirs, ours]) => [theirs, ours ?? null]));

test("the guide's table is the webhook's map, row by row, and the sync's is the same but for what is ignored", () => {
  const webhook = map("backend/app/integrations/gophish_webhook.py", "EVENT_MAP");
  const rows = Object.fromEntries([...part(GUIDE, "## 5. Event mapping")
    .matchAll(/\| `([A-Z][\w ]+)`\s*\| (?:`(\w+)`|\*\(ignored\)\*)\s*\|/g)].map(([, theirs, ours]) => [theirs, ours ?? null]));
  expect(Object.keys(webhook)).toHaveLength(7);
  expect(rows).toEqual(webhook);
  const stored = Object.fromEntries(Object.entries(webhook).filter(([, ours]) => ours !== null));
  expect(map("backend/app/integrations/gophish_sync.py", "_EVENT_MAP")).toEqual(stored);
  expect(stored["Email Sent"]).toBe("sent");
});

test("what a send does: nothing in the HRS, a zero in the Susceptibility Index after the wait, and no script tells one", () => {
  const text = part(GUIDE, "## 5. Event mapping");
  expect(WAIT()).toBe(7);
  expect(text).toContain(`${WAIT()} days after the last send`);
  expect(text).toMatch(/never part of the HRS/);
  const taken = one("backend/app/api/schemas.py", /\nEVENT_TYPES = \{([^}]*)\}/);
  expect(taken).not.toContain('"sent"');
  expect(text).toMatch(/events endpoints do not take a `sent` event/);
});

test("the upgrade's note is in both guides: the first sync back-fills, the index can go down once, the webhook alone does not", () => {
  const notes = [part(GUIDE, "### Upgrading an older install: the sends of past campaigns"),
    part(ADMIN, "### Sent emails in the Susceptibility Index")];
  for (const note of notes) {
    expect(note).toContain("**Sync now**");
    // not everybody's: it stays where nothing is left to lower, or the evidence floor holds it - worked out by the engine
    // in the backend's test_what_the_upgrade_does_to_the_index.py, which reads the same sentence
    expect(note).toMatch(/of people who ignored (?:a past campaign|one of them) can (?:therefore )?go down/);
    expect(note).toMatch(/down, once|down, with nothing new done by them/);
    expect(note).toMatch(/[Ii]t stays as it is for somebody whose index is 0, or whose campaigns are few and old\./);
    expect(note).not.toMatch(/everybody|moves once/);
    expect(note).toMatch(/uses only the webhook/);
    expect(note).toMatch(/The HRS[^.]*(?:do|does) not (?:move|change)/);
  }
  expect(notes[1]).toContain("At the upgrade the index can go down, once.");
  expect(notes[1]).toContain(`${WAIT()} days`);
  expect(flat(read("frontend/src/components/integration/GoPhishSyncPanel.jsx"))).toContain("Sync now");
  // the portal never reads the index: none of its modules names it
  const portal = readdirSync(join(process.cwd(), "..", "portal", "app")).filter((file) => file.endsWith(".py"));
  expect(portal).toContain("remediation.py");
  for (const file of portal) expect(read(`portal/app/${file}`), file).not.toMatch(/susceptib/i);
});

// The user's decision of 22 December 2026 ("Stop counting them"): a local run completed or halted before the wait was over
// is no ignored email for who only got it. The documents are held to each other, to the wait's own number and to the rule
// (engine.cut_short, and what service.load_tenant_inputs asks it of); what it does is held by the backend's tests
test("a local run ended before the wait is over is not counted, wherever the rule is told - and why", () => {
  const early = `A local run that was completed or halted before those ${WAIT()} days had passed is not counted`;
  const places = {
    [GUIDE]: part(GUIDE, "## 5. Event mapping"),
    [`${ADMIN}, the calculation`]: flat(read(ADMIN)).match(/The Susceptibility Index always uses the weighted mean\.[\s\S]*?\. To change the way/)?.[0],
    [`${ADMIN}, the sends`]: part(ADMIN, "### Sent emails in the Susceptibility Index"),
    "docs/Capstone2_Spec.md": part("docs/Capstone2_Spec.md", "### Secondary metric B: Susceptibility Index"),
    "docs/Evaluation.md": part("docs/Evaluation.md", "#### Ignored campaigns"),
  };
  for (const [where, text] of Object.entries(places)) expect(text, where).toContain(early);
  // "before": one that ended at the 7 days counts. "completed or halted": either is a run's one end. "not counted": left
  // out of all that is scored, for who was only sent it
  const [, sign, wait] = one("backend/app/scoring/engine.py", /\ndef (cut_short\([\s\S]*?)\n\n\n/)
    .match(/\n {4}return _as_utc\(ended_at\) - ignored\.sent_at (\S+) timedelta\(days=C\.(\w+)\)$/) ?? [];
  expect([sign, wait]).toEqual(["<", "IGNORED_AFTER_DAYS"]);
  const load = one("backend/app/scoring/service.py", /\ndef load_tenant_inputs\(([\s\S]*?)\n\n\n/);
  expect(load).toMatch(/\n {4}ended_at = func\.coalesce\(SimRun\.halted_at, SimRun\.completed_at\) /);
  expect(load).toContain("\n        if cid in ends:\n            only_sent = ignored_campaign(events, ctx)\n"
    + "            if only_sent is not None and cut_short(only_sent, ends[cid]):\n                continue\n");
  // why: in the guides, in the same words
  const why = `An ignored email makes a person look safer in the index, so it counts only when they had the full ${WAIT()} days `
    + "to react.";
  for (const where of [GUIDE, `${ADMIN}, the sends`]) expect(places[where], where).toContain(why);
  // a GoPhish campaign ended early counts as before: the ends are the local runs' own rows' alone
  expect(places[GUIDE]).toContain("A GoPhish campaign counts whenever it was completed");
  expect(load.match(/\n +ends = .*/g)).toEqual(["\n    ends = dict(session.execute(select(SimRun.campaign_id, ended_at)"]);
  // and where a manager is told to press Complete
  const steps = part(ADMIN, "## Simulations: local runs");
  const end = steps.slice(steps.indexOf("7. End the run."), steps.indexOf("### What the page shows"));
  expect(end).toContain(`A run ended before ${WAIT()} days have passed since its send counts for nobody who did nothing with their email: `
    + "it does not lower their Susceptibility Index.");
  // no place tells the wait without it: each that names it in days is one of these
  const told = (path) => (flat(read(path)).match(new RegExp(`(?:from|once) ${WAIT()} days (?:after|have passed)`, "g")) ?? []).length;
  expect([GUIDE, ADMIN, "docs/Capstone2_Spec.md", "docs/Evaluation.md"].map(told)).toEqual([1, 2, 1, 2]);
});

test("the opening: GoPhish runs the campaigns to real mailboxes, and a local run needs none", () => {
  const text = flat(read(GUIDE));
  const opening = text.slice(0, text.indexOf("## 1. "));
  expect(opening).not.toMatch(/This platform is the \*\*scoring and analytics\*\* layer\. The phishing simulation itself/);
  expect(opening).toMatch(/real mailboxes/);
  expect(opening).toMatch(/local runs/);
  expect(opening).toContain("Sent/Opened/Clicked/");
  expect(text).not.toContain("The offensive/simulation surface stays entirely in GoPhish");
});

test("beacon.js on a GoPhish page: what it tells, when, and that the hosted copy must be replaced", () => {
  const text = part(GUIDE, "## 5. Event mapping");
  expect(text).toContain("`instrumentation/beacon.js`");
  expect(text).toContain(`once it passes ${number("instrumentation/beacon.js", "var PASSES_SECONDS")} seconds`);
  expect(text).toMatch(/copy the new file/i);
  for (const kind of ["dwell", "field_focus", "typed_no_submit"]) {
    expect(read("instrumentation/beacon.js")).toContain(`{ type: "${kind}"`);
    expect(text).toContain(`\`${kind}\``);
  }
});

test("a tracker blocker on a GoPhish page: the measured depth is a lower bound, in the guide and in the evaluation's limits", () => {
  for (const text of [part(GUIDE, "## 5. Event mapping"), part("docs/Evaluation.md", "## 3. ")]) {
    expect(text).toMatch(/blocks trackers/);
    expect(text).toMatch(/\blower bound\b/);
  }
  // why: there the script is a file of that name, and it tells by sendBeacon first
  expect(read("instrumentation/README.md")).toMatch(/<script src="[^"]*\/beacon\.js" defer>/);
  expect(read("instrumentation/beacon.js")).toMatch(/navigator\.sendBeacon\(url, [^\n]*\n\s+return;/);
});

test("a launch from the console: what GoPhish tells before it is saved is unmatched until a sync", () => {
  const launch = one("backend/app/api/manage/gophish.py", /\ndef gophish_launch_campaign\(([\s\S]*?)\n\ndef /);
  // GoPhish is asked first, the linked campaign saved after its answer
  expect(launch.indexOf("_gpa.create_campaign(")).toBeGreaterThan(-1);
  expect(launch.indexOf("_record_launch(db")).toBeGreaterThan(launch.indexOf("_gpa.create_campaign("));
  expect(one("backend/app/api/manage/gophish.py", /\ndef _record_launch\(([\s\S]*?)\n\ndef /)).toContain("db.commit()");
  expect(read("backend/app/integrations/gophish_webhook.py")).toContain("gophish webhook unmapped:");
  const text = part("docs/INTEGRATIONS_GUIDE.md", "### Scoring linkage");
  expect(text).toMatch(/while the launch is still being saved[^.]*"unmapped"/);
  expect(text).toMatch(/\*\*Sync now\*\* brings them/);
});

test("the specification: an ignored email is no part of the HRS and a zero in the index after the wait", () => {
  const scoring = part("docs/Capstone2_Spec.md", "## 11. Scoring system");
  expect(scoring).not.toContain("hides behind ignored emails");
  expect(scoring).not.toContain("neither hides behind ignored emails");
  expect(scoring).toMatch(/An email a person ignored is not part of the HRS/);
  expect(scoring).toContain(`once ${WAIT()} days have passed since it was sent`);
});

test("Manage's Sent figure is said: people, apart from the events, and what a dash means", () => {
  expect(flat(read("frontend/src/components/ManageCampaigns.jsx"))).toMatch(/<th[^>]*>Sent<\/th>/);
  const text = part(ADMIN, "## Management: the Manage page");
  expect(text).toMatch(/\*\*Sent\*\* is how many people were sent the campaign/);
  expect(text).toMatch(/"-" means that no send was ever recorded/);
});
