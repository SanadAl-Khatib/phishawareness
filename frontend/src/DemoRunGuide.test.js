// Phase 9c, Doc7 (the plan's section 11; decisions 9 and 36 (1); CP-16, CP-17, SR-15, N3129): docs/DEMO_RUN_GUIDE.md,
// the page the person who shows the demo follows in front of the judges. A wrong word there is found in front of them,
// so it is held to the code word by word: every word in bold and every quoted one is what the named file draws or
// prints (both ways: a new one in the guide needs its file here), and every number is the code's. Who is in the demo
// and what their scores come to is held by the backend's own test, test_demo_run_guide.py, on a database the demo's
// seed made. The guide is read as a file, its lines joined.
import { createElement } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";
import RunView from "./components/simulations/RunView.jsx";
import { FAILURES } from "./draftWords.js";
import { orgLabels } from "./orgNames.js";
import { localDate } from "./time.js";
import { flat, isThere, number, one, part, read, words } from "./test/documents.js";
import { CONTEXT, FAILED, MANAGER, PREVIEW, RUN3, RUN_READ, act, draft, nobodyIn } from "./test/simRuns.js";
import { fakeServer, signIn } from "./test/server.js";

const GUIDE = "docs/DEMO_RUN_GUIDE.md";
const APP = "frontend/src/App.jsx";
const WORDS = "frontend/src/draftWords.js";
const UI = "frontend/src/components";
const RUN = `${UI}/simulations`;
const RUNS = "backend/app/api/sim_runs.py";
const CONSTANTS = "backend/app/scoring/constants.py";
const LANDING = "backend/app/static/sim_landing.html";
const KEPT = "backend/scripts/demo_kept.py";
const READY = "backend/scripts/demo_ready.py";
const guide = () => flat(read(GUIDE));
const step = (n) => part(GUIDE, `### Step ${n}. `);

// what a file draws or prints: its comments left out, a text written in pieces joined, an entity as its character
const says = (path) => {
  const text = read(path).replace(/^\s*(?:\/\/|#|REM\b).*$/gm, "");
  const joined = path.endsWith(".py") ? text.replace(/"\s*\n\s*f?"/g, "") : text.replace(/(["'`])\s*\+\s*(["'`])/g, "");
  return flat(joined).replaceAll("&apos;", "'");
};
// ... a short word as a text of its own there, never a part of a name in the code
const draws = (text, word) => {
  if (word.length > 14) return text.includes(word);
  const plain = word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(?:[>"'\`}|]\\s*|\\] )${plain}(?:\\s*[<"'\`{:]| [-(])`).test(text);
};
const listed = (byFile) => Object.values(byFile).flat();

// the words the guide writes in bold, by the file that draws them
const BOLD = {
  [APP]: ["AI provider", "Overview", "People", "Simulations", "Manage", "Organisation", "Recompute", "Recomputing...",
    "Sign out", "How this score is calculated"],
  [`${UI}/ThemeSwitch.jsx`]: ["Dark mode"],
  [`${UI}/AIProvider.jsx`]: ["Model", "People in a run", "Drafts a day", "Dollars a day", "Save", "Test",
    "The organisations allowed to draft with Claude", "Remove the key", "Settings", "Claude API key"],
  [`${UI}/StillThere.jsx`]: ["Stay signed in"],
  [`${UI}/SignedOut.jsx`]: ["Sign in again"],
  [`${UI}/ConfirmNetwork.jsx`]: ["Go on"],
  [`${UI}/Login.jsx`]: ["Sign in"],
  [`${UI}/CodeStep.jsx`]: ["Enter your code", "Sign in"],
  [`${UI}/Entrance.jsx`]: ["Try again"],
  [`${UI}/Organisations.jsx`]: ["All organisations", "Open", "Load sample data"],
  [`${UI}/Overview.jsx`]: ["Risk band distribution", "Department heatmap", "Campaigns"],
  [`${UI}/Simulations.jsx`]: ["+ New run"],
  [`${RUN}/RunForm.jsx`]: ["Name", "Tier", "Attack vector", "Who gets it", "A whole department", "Department",
    "Make the run"],
  [`${RUN}/run.js`]: ["Tier 1 - generic", "Tier 3 - manager impersonation", "Credential harvest", "Link only"],
  [`${RUN}/RunList.jsx`]: ["Open"],
  [`${RUN}/RunView.jsx`]: ["Back to the runs"],
  [`${RUN}/RunHead.jsx`]: ["Drafted", "Approved", "Sent", "Running", "Completed", "Complete", "Halt"],
  [`${RUN}/DraftStep.jsx`]: ["Draft with Claude", "Drafting...", "Draft the missing email with Claude",
    "Use this kept draft", "Use the simulated draft"],
  [`${RUN}/DraftCard.jsx`]: ["The draft from their manager", "The Tier 2 draft", "Approve this draft",
    "Write this one again with Claude"],
  [`${RUN}/SendStep.jsx`]: ["Send it to the demo inbox"],
  [`${RUN}/DemoInbox.jsx`]: ["Demo inbox", "Open", "Report phishing"],
  [`${RUN}/LiveTrace.jsx`]: ["Live trace"],
  [`${RUN}/trace.js`]: ["Sent", "Opened", "Clicked the link", "Focused a field", "Typed without sending",
    "Sent the form", "Reported"],
  [LANDING]: ["Sign in to continue", "Work email", "Password", "Sign in"],
  [`${RUN}/RunCalculation.jsx`]: ["The calculation", "Everyone in the run", "HRS before the run", "HRS now"],
  [`${UI}/EmployeeDrawer.jsx`]: ["Compromise depth by campaign"],
  [`${UI}/ScoreExplanation.jsx`]: ["How this score adds up", "How this score is calculated"],
  [`${UI}/ScoreCalculation.jsx`]: ["The formula", "The half-life", "A worked example", "The bands",
    "Today's weights beside the team's study"],
  [`${UI}/Manage.jsx`]: ["Settings"],
  [`${UI}/ManageSettings.jsx`]: ["Scoring model"],
};
// ... in bold too, and held apart: a button that counts (below), two people of the demo (the backend's test)
const BOLD_APART = ["Dana Barakat", "Farah Hamdan", "Send to 9 people"];

// the quoted words, by the file that draws or prints them
const QUOTED = {
  [`${UI}/AIProvider.jsx`]: ["Claude answered in", "(set - leave blank to keep)"],
  [APP]: ["Signed in until"],
  [`${UI}/StillThere.jsx`]: ["Still there?"],
  [`${UI}/People.jsx`]: ["Search by name or job title"],
  [`${UI}/Entrance.jsx`]: ["Could not check the server"],
  [`${UI}/SignedOut.jsx`]: ["Signed out after inactivity"],
  [`${UI}/ConfirmNetwork.jsx`]: ["Type your code to go on"],
  "Start-Demo.bat": ["PhishAwareness demo - API", "PhishAwareness demo - console", "The demo is running",
    "The demo did not start", "The console's packages are missing or not complete"],
  [READY]: ["Something already answers on port"],
  "backend/scripts/demo_seed.py": ["the demo is starting or running already"],
  [KEPT]: ["Something answers on port", "There is no kept copy to put back", "[OK] The kept copy was taken",
    "[OK] The kept copy (taken"],
  [`${UI}/Simulations.jsx`]: ["No new run yet: the super administrator has not allowed this organisation"],
  [`${RUN}/RunForm.jsx`]: ["too many for a run"],
  [`${RUN}/RunList.jsx`]: ["not sent"],
  [`${RUN}/RunHead.jsx`]: ["Next: draft its email.", "It is completed: its links record nothing any more."],
  [`${RUN}/RunView.jsx`]: ["Complete this run?", "Approved."],
  [`${RUN}/DraftStep.jsx`]: ["or one approved for an earlier run"],
  [`${RUN}/DraftCard.jsx`]: ["waits for approval", "approved"],
  [WORDS]: ["Its red flags", "No Claude key is set",
    "Claude could not be reached - check this PC's internet connection."],
  [`${RUN}/SendStep.jsx`]: ["I confirm this phishing simulation is authorised for these people."],
  [`${RUN}/DemoInbox.jsx`]: ["You stand in for", "reported"],
  [`${RUN}/LiveTrace.jsx`]: ["live", "not up to date"],
  [`${RUN}/trace.js`]: ["without engaging - protective credit", "counted in the sent form"],
  "backend/app/static/sim_teaching.html": ["This was a phishing simulation"],
  [`${UI}/DraftFrame.jsx`]: ["Simulated - not written by Claude"],
  "backend/app/ai/caps.py": ["Today's drafts are used up"],
};
// ... a part of a longer text, and a word the code holds as a name: what stands there
const IN_CODE = {
  "was put back": [KEPT, ") was put back: {demo}."],
  "partial credit": [`${RUN}/trace.js`, '"also engaged - partial credit"'],
  "a mild one can lower it": [`${RUN}/RunCalculation.jsx`, "older ones counting less, so a mild one can lower it."],
  running: [`${RUN}/Status.jsx`, 'running: "band-Low"'],
  halted: [`${RUN}/Status.jsx`, 'halted: "band-High"'],
};
// ... what the person types, two sections of another document, two events of the demo (the backend's test), and what is
// worked out (held below)
const QUOTED_APART = ["Kept drafts", "Judges", "Dana Barakat", "Quarter-end close", "Email system move", "HR - 9 people",
  "At most 10 people a run.",
  "Claude is writing two emails - each can take up to about two minutes.", "57 of at most 57 points",
  "Dana Barakat's score if nothing more happens", "AI provider: Claude for the local runs", "Simulations: local runs"];
// what the person may say is theirs, no word of the screen
const onScreen = () => guide().replace(/\*You can say(?:,\*[^":]*:|:\*) "[^"]*"/g, "");
const found = (text, pattern) => [...new Set([...text.matchAll(pattern)].map((match) => match[1]))].sort();
const all = (...lists) => [...new Set(lists.flat())].sort();

test("every word in bold is on the screen as written - and every file that draws it still does", () => {
  expect(found(guide(), /\*\*(.+?)\*\*/g)).toEqual(all(listed(BOLD), BOLD_APART));
  for (const [file, its] of Object.entries(BOLD)) {
    for (const word of its) expect(draws(says(file), word), `${file}: ${word}`).toBe(true);
  }
});

test("every quoted word is what the page or the program says", () => {
  expect(found(onScreen(), /"([^"]+)"/g)).toEqual(all(listed(QUOTED), Object.keys(IN_CODE), QUOTED_APART));
  // demo_kept.main writes a refusal's first letter as a capital
  expect(read(KEPT)).toContain("{str(e)[:1].upper()}{str(e)[1:]}");
  const refusals = (text) => text.replace(/(Refused\(f?")(\w)/g, (_, before, first) => before + first.toUpperCase());
  for (const [file, its] of Object.entries(QUOTED)) {
    const text = file === KEPT ? refusals(says(file)) : says(file);
    for (const word of its) expect(draws(text, word), `${file}: ${word}`).toBe(true);
  }
  for (const [word, [file, code]] of Object.entries(IN_CODE)) expect(says(file), `${file}: ${word}`).toContain(code);
  expect(says(`${RUN}/Status.jsx`)).toMatch(/<span className="dot" \/>\{status\}/);
  // the two sections it sends the reader to
  for (const heading of ["## AI provider: Claude for the local runs", "## Simulations: local runs"]) {
    expect(read("docs/Administration.md")).toContain(`\n${heading}`);
  }
});

test("the words that hold a number or a name, as the page builds them", () => {
  expect(says(`${UI}/shared.jsx`)).toContain('people = (k) => `${k} ${k === 1 ? "person" : "people"}`');
  expect(says(`${RUN}/RunForm.jsx`)).toContain(
    '{name} - {people(n)}{n > cap ? ", too many for a run: pick people instead" : ""}');
  expect(says(`${RUN}/SendStep.jsx`)).toContain("`Send to ${people(run.people.length)}`");
  expect(says(`${RUN}/RunForm.jsx`)).toContain("At most {people(cap)} a run{whose}.");
  expect(step(3)).toContain(`"At most ${number("backend/app/ai/provider.py", "PER_RUN_CEILING")} people a run."`);
  const writing = says(`${RUN}/DraftStep.jsx`);
  expect(writing).toMatch(/Claude is writing\{" "\}/);
  expect(writing).toContain('? "two emails - each" : "the email - it"} can take up to about two minutes.');
  expect(says(`${UI}/WhatIf.jsx`)).toContain("`${found.name}'s score if nothing more happens`");
  expect(says(`${RUN}/trace.js`)).toContain("`${p.compromise_depth} of at most ${most} points`");
  expect(says(`${RUN}/DraftCard.jsx`))
    .toContain("As ${part.people[0]?.full_name || framed.full_name} will receive it:");
});

test("the files, the addresses and the ports are the launcher's", () => {
  const text = guide();
  for (const file of ["Start-Demo.bat", "Keep-Demo.bat", "Reset-Demo.bat", "Start-PhishAwareness.bat", "setup.bat",
    "SECURITY.md", "docs/Administration.md"]) {
    expect(isThere(file), file).toBe(true);
    expect(text, file).toContain(`\`${file}\``);
  }
  const start = read("Start-Demo.bat");
  expect(start).toContain('start "" http://localhost:5173');
  const starting = part(GUIDE, "### Start the demo and sign in");
  expect(starting).toContain("opens at `http://localhost:5173`. The address must say `localhost`.");
  expect(one(READY, /^PORTS = \(([^)]*)\)/m)).toBe("8000, 5173");
  expect(text).toContain("the same two ports, 8000 and 5173");
  expect(text).toContain(`waits up to ${number(READY, "WAIT_S")} seconds for them`);
  // ... and longer for an API that is still starting, which the window says (N3890)
  expect(says(READY)).toContain("The demo's API is still starting: this PC is busy. Leave the black windows open.");
  expect(starting).toContain("If it says that the demo's API is still starting, the PC is busy. Leave the windows open: "
    + `it waits up to ${number(READY, "LATE_S") / 60} minutes in all.`);
  // two starts, whenever the second one comes: it is refused, the first goes on (test_demo_start.py) - by the lock until
  // the demo answers, then by its ports, whose line says so too; the API's own window says the lock's words (demo_api.py)
  expect(starting).toContain('"the demo is starting or running already": the file was double-clicked twice. '
    + "Close this window only, the other one starts the demo.");
  expect(says("backend/scripts/demo_api.py")).toContain("the demo is starting or running already");
  expect(starting).toContain('"Something already answers on port": the same, if the demo\'s two windows are open.');
  expect(says(READY)).toContain("The demo itself, started already? Close this window only.");
  // a half-made node_modules is refused, and setup.bat makes it again (npm ci)
  expect(start).toMatch(/node_modules\\\.package-lock\.json" goto NONODE/);
  expect(starting).toContain("an install was stopped half-way. Run `setup.bat` once");
  expect(read("setup.ps1")).toMatch(/^ {4}npm ci\r?$/m);
  // the real launcher asks its ports first, the demo's two among them, and starts nothing when one is taken
  expect(read("Start-PhishAwareness.bat")).toMatch(/ports_free\.py\r?\nif errorlevel 1 goto TAKEN/);
  expect(read("backend/scripts/ports_free.py")).toMatch(/^PORTS = \{8000: [^}]*\b5173: /m);
  expect(part(GUIDE, "## 6. What never to do on the day")).toContain("While the demo runs it finds the ports taken and "
    + "starts nothing; started first, it keeps the demo from starting.");
  // it installs nothing and leaves the trusted countries off, so neither is a step here
  expect(start).toContain('set "SIGN_IN_COUNTRIES=off"');
  expect(start).toContain('set "NIGHTLY_RECOMPUTE=0"');
  // both steps refuse while the demo runs; what is replaced is set aside
  expect(one(KEPT, /\ndef keep\([\s\S]*?"""[\s\S]*?"""([\s\S]*?)\n\ndef reset/)).toContain("_stopped()");
  expect(one(KEPT, /\ndef reset\([\s\S]*?"""([\s\S]*)/)).toContain("_stopped()");
  expect(text).toContain("Both refuse while the demo runs");
});

test("the sign-in's times, and the question before it ends", () => {
  const sessions = "backend/app/accounts/sessions.py";
  const idle = one(sessions, /^IDLE = timedelta\(minutes=(\d+)\)/m);
  const whole = one(sessions, /^ABSOLUTE = timedelta\(hours=(\d+)\)/m);
  expect(guide()).toContain(`A sign-in lasts at most ${whole} hours, and it ends after ${idle} minutes without use.`);
  expect(one("frontend/src/sessionWatch.js", /^export const WARN_MS = (\d+) \* 60_000;/m)).toBe("2");
  expect(guide()).toContain('The question "Still there?" comes two minutes before that');
  // the last thing before the slides, and again in the discussion: a poll is no use (SR-02), another view is
  expect(part(GUIDE, "### The last thing before you speak")).toContain("Press **People**, then **Overview**.");
  expect(part(GUIDE, "### Back to the slides")).toContain(`${idle} minutes without use end the sign-in here too`);
});

test("the settings to check, against the page's own bounds and the demo's department", () => {
  const settings = part(GUIDE, "## 1. Prepare the demo");
  const PROVIDER = "backend/app/ai/provider.py";
  expect(settings).toContain(`| **People in a run** | ${number(PROVIDER, "PER_RUN_CEILING")}. With fewer than 9`);
  const [, low, high] = one(PROVIDER, /\nBOUNDS = (\{[\s\S]*?\})/).match(/"daily_draft_cap": \((\d+), (\d+)\)/);
  const [, drafts] = settings.match(/\*\*Drafts a day\*\* \| (\d+) or more/);
  expect(Number(drafts)).toBeGreaterThanOrEqual(Number(low));
  expect(Number(drafts)).toBeLessThanOrEqual(Number(high));
  // the model the user chose, which a new install starts with
  const model = one("backend/app/db/models.py", /\nAI_DEFAULT_MODEL = "([^"]+)"/);
  expect(settings).toContain(`| **Model** | ${one(PROVIDER, new RegExp(`"${model}", "([^"]+)"`))} |`);
  // a new key or another tick needs the code, the rest does not (AIProvider's `coded`)
  expect(says(`${UI}/AIProvider.jsx`)).toContain('const coded = key !== "" || ticksChanged;');
  expect(settings).toContain("A new key or another tick also needs the code from your authenticator app");
  // the key's field: dots, and nothing a browser offers to save (N3808)
  expect(says(`${UI}/AIProvider.jsx`)).toContain("{...STORED_SECRET}");
  expect(one("frontend/src/hooks.js", /export const STORED_SECRET = (\{[^}]*\})/)).toMatch(/type: "text".*autoComplete: "off"/s);
  expect(settings).toContain("A key you type is shown as dots, and Brave and Edge do not offer to save it.");
  // no <form>: Enter in a field saves nothing (SR-11)
  expect(says(`${UI}/AIProvider.jsx`)).not.toMatch(/<form|onKeyDown|onSubmit/);
  expect(settings).toContain("press **Save**: the Enter key does not save here.");
  // a Test that fails says why, in red (the alert region): the key, the credit, the internet among the reasons
  expect(says(`${UI}/AIProvider.jsx`)).toContain('<div role="alert" className={tested.failed || sampleErr');
  expect(["authentication", "billing", "network"].map((kind) => /the key|credit|internet/.exec(FAILURES[kind])[0]))
    .toEqual(["the key", "credit", "internet"]);
  expect(settings).toContain("A red line instead says what is wrong: the key, the credit or the internet, for example.");
});

test("the points of steps 7 to 9 are the scoring model's", () => {
  const points = Object.fromEntries([...one(CONSTANTS, /\nCD_POINTS = \{([\s\S]*?)\n\}/).matchAll(/"(\w+)": (\d+)/g)]
    .map(([, name, n]) => [name, Number(n)]));
  const parts = [points.opened, points.clicked, points.dwell_over_threshold, points.field_focus, points.submitted];
  const depth = parts.reduce((sum, n) => sum + n, 0);
  const weight = Number(one(CONSTANTS, /\nTIER_SEVERITY = \{1: [\d.]+, 2: [\d.]+, 3: ([\d.]+)\}/));
  expect(step(9)).toContain(`${parts.join(" + ")} = ${depth}`);
  const risk = Number((depth * weight).toFixed(2));
  expect(step(9)).toContain(`${depth} x ${weight} = ${risk}: her depth, the weight of a Tier 3 email`);
  expect(step(7)).toContain(`is ${depth}, and under it stands "${depth} of at most ${depth} points"`);
  expect(says(`${RUN}/trace.js`)).toContain(`const MOST = { form: ${depth},`);
  // left too early: no stay
  const stay = number(CONSTANTS, "DWELL_THRESHOLD_SECONDS");
  const early = depth - points.dwell_over_threshold;
  const times = (n) => `${n} x ${weight} = ${Number((n * weight).toFixed(2))}, and her score in step 9`;
  expect(step(7)).toContain(`*If the number is ${early},* the page was left before ${stay} seconds were over.`);
  expect(step(7)).toContain(times(early));
  expect(step(7)).toContain(`only when it is longer than ${stay} seconds`);
  // the page's script stopped by the browser (9c's rehearsal): what the server records by itself is left
  const alone = points.opened + points.clicked + points.submitted;
  expect(step(7)).toContain(`*If the number is ${alone},* the browser stopped the page's script`);
  expect(step(7)).toContain(times(alone));
  expect(step(7)).toContain(`The number goes up to ${depth}.`);
  expect(part(GUIDE, "### The last half hour")).toMatch(/Use the browser you rehearsed with: Brave or Microsoft Edge/);
  expect(guide()).toContain(`multiplied by ${one(CONSTANTS, /\nREPORTED_AFTER_CLICK_MULTIPLIER = ([\d.]+)/)}`);
  expect(step(10)).toContain(`after ${number(CONSTANTS, "DECAY_HALF_LIFE_DAYS")} days it weighs half.`);
});

test("step 12's days are the page's, and step 10's parts in the page's order", () => {
  const days = one("frontend/src/explainApi.js", /WHAT_IF_DAYS = \[([^\]]*)\]/).split(",").map((n) => n.trim());
  expect(days[0]).toBe("0");
  expect(step(12)).toContain(`today, and in ${days.slice(1, -1).join(", ")} and ${days.at(-1)} days`);
  const titles = [...step(10).matchAll(/\*\*([^*]+)\*\*/g)].map(([, title]) => title).slice(1);
  const page = says(`${UI}/ScoreCalculation.jsx`);
  const mounted = [...page.slice(page.lastIndexOf('className="fade-in stack"')).matchAll(/<([A-Z]\w+) /g)]
    .map(([, name]) => name);
  const body = (name) => (page.split(`function ${name}(`)[1] || "").split(" function ")[0];
  const drawnBy = (title) => mounted.find((name) => body(name).includes(title));
  expect(titles.map(drawnBy)).toEqual(["Formula", "HalfLife", "Example", "Bands", "Weights"]);
});

test("the landing page: a form the browser holds to an address with an @, and nothing typed in it is sent", () => {
  const page = read(LANDING);
  expect(page).toContain('<input id="email" type="email"');
  expect(page).not.toMatch(/novalidate|required/);
  expect(page).not.toMatch(/<input[^>]*\bname=/);
  expect(step(7)).toContain("Without the @ the browser does not send the form.");
  expect(part(GUIDE, "## 8. If they ask"))
    .toContain("The fields of the landing page have no name, so the form is sent empty.");
  // ... and what it answers is on the page itself, not only the tab's title
  expect(read("backend/app/static/sim_teaching.html")).toContain("<h1>This was a phishing simulation</h1>");
  // it is there on 127.0.0.1 alone, and a browser signed in there is only told
  expect(one(RUNS, /\nLANDING_DEFAULT = "([^"]+)"/)).toBe("http://127.0.0.1:8000");
  expect(says("backend/app/api/sim_landing.py"))
    .toContain("found = None if _signed_in(request) else _target(db, request)");
});

test("without Claude: how long it is waited for, which emails are on offer, and the five minutes", () => {
  const text = part(GUIDE, "## 4. If Claude does not write the emails");
  expect(one("backend/app/ai/claude.py", /\nDEADLINE_S = (\d+)/)).toBe("150");
  expect(text).toContain("The program itself gives up a call without an answer only after two and a half minutes.");
  // the presenter gives up sooner: one limit, said in step 4 and here - and the way back is open while Claude writes
  expect(step(4)).toContain("*If nothing has come after 30 seconds, or a red line comes instead of the emails,*");
  expect(text).toContain("Give Claude 30 seconds, not more.");
  expect(says(`${RUN}/RunView.jsx`)).toContain('ref={back} onClick={onBack}>Back to the runs</button>');
  // a kept draft is Claude's, approved, of another run, for the same tier and vector - sent or not; the newest first
  const offered = one(RUNS, /\ndef _on_offer\(([\s\S]*?)\n\ndef /);
  for (const rule of ["m.DraftStatus.approved", "m.DraftProvider.anthropic", "d.vector == campaign.attack_vector",
    "m.DraftKind.main: campaign.tier", "d.campaign_id != campaign.id"]) expect(offered, rule).toContain(rule);
  expect(offered).not.toContain("sent_at");
  expect(text).toContain("the same tier and the same attack vector: Tier 3, Credential harvest");
  expect(says(RUNS)).toContain("order_by(d.approved_at.desc(), d.id.desc())");
  expect(number("backend/app/ai/breaker.py", "AFTER")).toBe(3);
  expect(one("backend/app/ai/breaker.py", /\nFOR = timedelta\(minutes=(\d+)\)/)).toBe("5");
  expect(text).toContain("After three failures in a row the program calls Claude no more for five minutes.");
});

// the run page itself, in the guide's run of two emails: `no` - what the request to Claude came to -, then a press of
// "Use this kept draft" for each of the two, in the order they are on offer (the newest approval first)
const SOME_DAY = "2026-12-30T17:00:00Z";
const kept = (kind) => draft({ id: `copy-${kind}`, kind, tier: kind === "main" ? 3 : 2, kept_from_at: SOME_DAY,
  preview: { ...PREVIEW, full_name: kind === "main" ? "Ana Lima" : "Cy Tran" } });
const FAILED_MAIN = draft({ ...FAILED, id: "f", kind: "main", tier: 3 });
describe.each([["Claude did not answer", [FAILED_MAIN], (run) => ({ body: run })],
  ["there is no key", [], () => ({ status: 409, body: { detail: FAILURES.no_key } })]])(
  "part 4's presses on the page itself - %s", (_, drafts, no) => {
    test.each([["the Tier 2 email", ["tier2_fallback", "main"]], ["the manager's", ["main", "tier2_fallback"]]])(
      "%s first: nothing is offered before Claude failed; each press brings one, and the offer stays till both are there",
      async (__, kinds) => {
        const offer = kinds.map((kind) => ({ id: `k-${kind}`, kind, approved_at: SOME_DAY }));
        const run = (...more) => ({ ...RUN3, kept: offer, drafts: [...drafts, ...more] });
        const [first, both] = [run(kept(kinds[0])), run(...kinds.map(kept))];
        signIn(MANAGER);
        const server = fakeServer({ ...nobodyIn(RUN3), [RUN_READ("r3")]: { body: run() },
          [act("draft", "r3")]: [no(run()), { body: first }, { body: both }] });
        render(createElement(RunView, { tenantId: "t1", id: "r3", made: { ...RUN3, kept: offer }, context: CONTEXT,
          onBack: () => {} }));
        const user = userEvent.setup();
        const button = (name) => screen.queryByRole("button", { name });
        const OTHERS = ["Use this kept draft", "Use the simulated draft"];
        for (const name of OTHERS) expect(button(name), name).toBeNull();
        await user.click(button("Draft with Claude"));
        await waitFor(() => { for (const name of OTHERS) expect(button(name), name).not.toBeNull(); });
        for (const n of [1, 2]) {
          await user.click(button("Use this kept draft"));
          await waitFor(() => expect(screen.getAllByRole("article")).toHaveLength(n));
          // between the two: still offered, and the button the guide says to leave
          for (const name of [...OTHERS, "Draft the missing email with Claude"]) {
            expect(Boolean(button(name)), `${n}: ${name}`).toBe(n === 1);
          }
        }
        expect(server.sent(act("draft", "r3")).slice(1).map((r) => r.json()))
          .toEqual(offer.map((k) => ({ use: "kept", draft: k.id })));
        expect(screen.getAllByRole("button", { name: "Approve this draft" })).toHaveLength(2);
      });
  });

test("... as the guide writes them", () => {
  const text = part(GUIDE, "## 4. If Claude does not write the emails");
  expect(text).toContain("Only after Claude has failed does the page offer other emails.");
  expect(text).toContain("That brings one of the two emails. Press it once more: that brings the other.");
  expect(text).toContain("Between the two presses the page also shows **Draft the missing email with Claude**. Leave it: "
    + "it asks Claude again.");
  expect(text).toContain("If only one of the two emails is missing, one press brings it.");
  // the simulated texts: one press for all that is missing (the server writes each kind the run needs)
  expect(text).toContain("Press **Use the simulated draft** once.");
  expect(says(RUNS)).toContain("kinds = [source.kind] if source is not None else [m.DraftKind(body.kind)] "
    + "if body.kind else needed for kind in kinds:");
});

test("two organisations of one name: the page adds the day each was created, and the demo's is the older", () => {
  const [demo, sample] = [["a", "2026-12-20T14:10:00Z"], ["b", "2026-12-31T09:00:00Z"]]
    .map(([id, created_at]) => ({ id, name: "Northwind Trading Co.", created_at }));
  const names = [...orgLabels([demo, sample]).values()];
  expect(names).toEqual([demo, sample].map((o) => `Northwind Trading Co. - created ${localDate(o.created_at)}`));
  expect([...orgLabels([demo]).values()]).toEqual(["Northwind Trading Co."]);
  expect(part(GUIDE, "## 5. If something else goes wrong"))
    .toMatch(/\| Two companies called Northwind Trading Co\., each with the day it was created \| [^|]*is the older one/);
  // "Load sample data" makes one of the demo's name; the demo's own is made before the API it is pressed on has started
  expect(says("backend/app/synthetic/generator.py")).toContain('tenant_name: str = "Northwind Trading Co."');
  expect(says("backend/scripts/demo_seed.py")).toContain('DEMO_NAME = "Northwind Trading Co."');
  const start = read("Start-Demo.bat");
  const api = start.indexOf('start "PhishAwareness demo - API"');
  expect(start.slice(api)).toMatch(/^start [^\r\n]* scripts\\demo_api\.py /);
  expect(read("backend/scripts/demo_api.py")).toContain('uvicorn.main(["app.main:app", *argv]');
  expect(start.indexOf('"%PYEXE%" scripts\\demo_seed.py')).toBeGreaterThan(-1);
  expect(start.indexOf('"%PYEXE%" scripts\\demo_seed.py')).toBeLessThan(api);
  expect(part(GUIDE, "## 6. What never to do on the day")).toContain("Do not press **Load sample data**");
});

test("the two addresses never to open are there, and why", () => {
  const never = part(GUIDE, "## 6. What never to do on the day");
  expect(read("backend/app/main.py")).toContain('_docs = None if settings.is_production() else "/docs"');
  expect(read("backend/app/api/security_headers.py")).toMatch(/\(\/docs, \/redoc\) load their assets from a CDN/);
  expect(never).toContain("`http://localhost:8000/docs`: it loads a script from the internet");
  expect(read("backend/app/api/routes_dev.py")).toContain('@router.get("/dev/outbox", response_class=HTMLResponse)');
  expect(read("Start-Demo.bat")).toContain('set "DEV_OUTBOX_VIEWER=1"');
  expect(never).toContain("`http://localhost:8000/dev/outbox` in front of others");
  expect(isThere("setup.bat")).toBe(true);
});

test("what it answers the judges: who a run may reach, what Claude is given, who may do it", () => {
  const text = part(GUIDE, "## 8. If they ask");
  expect(text).toContain(`at most ${number(RUNS, "MAX_PEOPLE")} people`);
  expect(words(RUNS, "RESERVED_DOMAINS")).toHaveLength(4);
  expect(text).toContain("no name, address, job title or score of anybody");
  expect(flat(read("SECURITY.md")))
    .toMatch(/The platform never sends it a person's name, email address,[^.]*job title or scores/);
  expect(says(RUNS)).toContain('_MANAGERS = require_roles("org_admin", "operator")');
  expect(text).toContain("The super administrator, the organisation's administrator and its operators.");
  // the real install's connections, which the demo's API leaves out (scripts-3)
  const own = one("backend/scripts/demo_api.py", /^THE_INSTALLS_OWN = \(([^)]*)\)/m);
  for (const name of ["GOPHISH_API_KEY", "ENTRA_CLIENT_SECRET", "LDAP_URI"]) expect(own).toContain(`"${name}"`);
  expect(text).toContain("leaves out the GoPhish and directory settings of the real installation");
  // the two halves of a score, as the server has them unless told otherwise
  const config = read("backend/app/config.py");
  expect(config).toContain('os.getenv("HRS_AGGREGATION", "blend")');
  expect(config).toContain('os.getenv("HRS_BLEND_ALPHA", "0.5")');
  expect(text).toContain("The score is made of two halves: the person's worst campaign, and the average of all their "
    + "campaigns.");
});

test("each step has its place in the table, and the clock adds up", () => {
  const session = part(GUIDE, "## 3. The session");
  const rows = [...session.matchAll(/\| (\d+:\d\d|if there is time) \| (\d*) ?\| ([^|]+) \| (\d+:\d\d) \|/g)]
    .map((row) => row.slice(1));
  const seconds = (clock) => clock.split(":").reduce((sum, n) => 60 * sum + Number(n), 0);
  expect(rows.filter(([, n]) => n).map(([, n]) => Number(n))).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  let at = 0;
  for (const [clock, n, what, about] of rows) {
    if (clock !== "if there is time") {
      expect(seconds(clock), what).toBe(at);
      at += seconds(about);
    }
    const more = clock === "if there is time" ? ", if there is time" : "";
    if (n) expect(session, what).toContain(`### Step ${n}. ${what} (${about}${more})`);
  }
  expect(session).toContain("### Back to the slides (0:15)");
  expect(at).toBe(12 * 60);
  expect(session).toContain("## 3. The session (12 minutes)");
  expect(guide()).toContain("| 3. The session | 12 minutes, after slide 24 |");
});

// it stays in the project and out of the submission archive, with this test: SubmissionArchive.test.js
test("it holds no key and no long dash", () => {
  expect(read(GUIDE)).not.toMatch(/sk-ant|[\u2013\u2014]/);
  // the date the key ends, said once - never anything of the key itself
  expect(guide().match(/21 January 2027/g)).toHaveLength(1);
});
