// Phase 9c, Doc-d1 and Doc-e: the pins that waited for other batches - the default model (F-a), the demo inbox's and
// the live trace's own words (R10-b/c), the page as its adversarial check left it (R10-d) with the run's calculation
// under it (CC-b), Manage's "-" where no send was ever recorded (D-b2). Each holds a sentence of the documents to the
// code that landed after it.
import { expect, test } from "vitest";
import { flat, one, part, read } from "./test/documents.js";

const PROVIDER = "backend/app/ai/provider.py";
const names = () => Object.fromEntries([...one(PROVIDER, /^MODELS = \(([\s\S]*?)\)\)/m)
  .matchAll(/"(claude-[\w-]+)", "(Claude [^"]+)"/g)].map(([, id, name]) => [id, name]));

test("F-a: the model a new install starts with is the one both documents name, and the others are all offered", () => {
  const start = names()[one("backend/app/db/models.py", /\nAI_DEFAULT_MODEL = "([^"]+)"/)];
  const spec = part("docs/Capstone2_Spec.md", "## 4. ");
  const guide = part("docs/Administration.md", "## AI provider: Claude for the local runs (Phase 9c)");
  for (const text of [spec, guide]) {
    expect(text).toContain(`${start} on a new install`);
    // every model a sentence offers is on the list: "can choose A, B or C instead" / "A, B and C can be chosen instead"
    const said = text.match(/(?:can choose ([^.]*(?:\.\d[^.]*)*) instead|([^.]*(?:\.\d[^.]*)*) can be chosen instead)/);
    const others = [...(said[1] ?? said[2]).matchAll(/Claude (?:Sonnet|Opus) \d\.\d/g)].map((m) => m[0]);
    expect(others.sort()).toEqual(Object.values(names()).filter((name) => name !== start).sort());
  }
});

test("R10-b/c: the guide's step 5 is the inbox's and the trace's own words", () => {
  const parts = (name) => flat(read(`frontend/src/components/simulations/${name}`).replace(/^\s*\/\/.*$/gm, ""));
  const text = part("docs/Administration.md", "## Simulations: local runs (Phase 9c)");
  for (const label of ["Open", "Report phishing"]) {
    expect(parts("DemoInbox.jsx"), label).toContain(`"${label}"`);
    expect(text, label).toContain(label);
  }
  expect(parts("DemoInbox.jsx")).toContain("You stand in for");
  expect(text).toContain("you stand in for them");
  expect(parts("LiveTrace.jsx")).toContain("<h2>Live trace</h2>");
  expect(text).toContain("The live trace beside the inbox");
  expect(parts("LiveTrace.jsx")).toContain("Press Recompute");
});

test("R10-d, CC-b: ... and its numbered names, its depth in points, and the calculation under the two", () => {
  const drawn = (name) => flat(read(`frontend/src/components/simulations/${name}`).replace(/^\s*\/\/.*$/gm, ""));
  const text = part("docs/Administration.md", "## Simulations: local runs (Phase 9c)");
  // once it runs, the inbox and the trace come to the top of the window
  // (but where a press was refused as the run ran already: then the head, which says so)
  const live = drawn("RunLive.jsx");
  expect(live).toContain('if (run.status !== "running" || watched.current) return; watched.current = true; '
    + "if (!below) toTheTop(box.current);");
  expect(live).toMatch(/<div className="sim-live" ref=\{box\}> <DemoInbox [\s\S]*?<LiveTrace /);
  expect(drawn("toTheTop.js")).toContain('box.scrollIntoView?.({ block: "start" });');
  expect(text).toContain("the page brings the demo inbox and the live trace to the top");
  // two people of one name (run.js numbered)
  expect(drawn("run.js")).toContain("full_name: `${p.full_name} (${ids.sort().indexOf(p.employee_id) + 1})`");
  expect(text).toContain("Two people of one name are numbered, (1) and (2)");
  // the most a run of each vector can come to (trace.js MOST, held to constants.py by the trace's own test)
  const [, form, link] = drawn("trace.js").match(/const MOST = \{ form: (\d+), link: (\d+) \};/);
  expect(drawn("trace.js")).toContain("`${p.compromise_depth} of at most ${most} points`");
  expect(text).toContain(`"${form} of at most ${form} points"`);
  expect(text).toContain(`${link} in a Link only run`);
  // the calculation, its two scores by their own names
  const calculation = drawn("RunCalculation.jsx");
  expect(calculation).toContain("<h2>The calculation</h2>");
  expect(text).toContain("**The calculation** under them");
  expect(calculation).toContain('words="HRS before the run"');
  expect(calculation).toContain('words="HRS now"');
  expect(text).toContain("the person's HRS before the run and now");
  // Open and Report are one event each, however often they are pressed
  expect(drawn("DemoInbox.jsx")).toContain("Open and Report phishing are recorded as theirs, once each.");
  expect(text).toContain("Open and Report phishing are recorded as theirs, once each");
});

test("D-b2: Manage draws \"-\" for a campaign no send was ever recorded for", () => {
  // the server's null (its name in schemas.CampaignOut), drawn as a dash and never as 0
  expect(read("backend/app/api/schemas.py")).toMatch(/\n {4}sent: (?:Optional\[int\]|int \| None) = None/);
  expect(flat(read("frontend/src/components/ManageCampaigns.jsx"))).toMatch(/c\.sent (?:\?\? "-"|=== null \? "-" : c\.sent)/);
  expect(part("docs/Administration.md", "## Management (the \"Manage\" page / API)"))
    .toContain('"-" means that no send was ever recorded for it');
});
