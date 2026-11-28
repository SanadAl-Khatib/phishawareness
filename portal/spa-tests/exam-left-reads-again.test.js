// F1 point 2b, completed (the manager's reading of 2b): "Submit answers" answered once the lesson was left changes what
// the dashboard's pages are drawn from - a pass completes the module, a miss uses an attempt - but nothing marked the
// dashboard's data out of date (only "I have read and agree" did): "My training", chosen next, was drawn from the list
// read when "<- Back to my training" was pressed, before the answer - the module not shown completed. Now an exam's
// answer on a page left marks it too: the next page chosen reads the dashboard again, as after a policy acknowledged.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const LESSON = "GET /api/portal/assignments/a1";
const EXAM = "POST /api/portal/assignments/a1/exam";
const assignment = (status, best = 0) => ({ id: "a1", status, reason: "manual", best_score: best,
                                            module: { title: "USB safety", kind: "remediation", level: 1,
                                                      description: "A lesson." } });
const LESSON_BODY = { body: {
  module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null,
            resource_url: null, lesson_html: "<p>Lesson.</p>" },
  questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }],
  unlocked: true, watched_seconds: 60 } };
const PASSED = { body: { results: [{ correct_index: 1, explanation: "Hand it in." }], passed: true,
                         restudy_required: false, attempts_left: 2, correct: 1, total: 1, score: 1,
                         pass_threshold: 0.7 } };
const NOT_PASSED = { body: { passed: false, restudy_required: false, attempts_left: 2, correct: 0, total: 1,
                             score: 0, pass_threshold: 0.7 } };
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const current = () => {
  const on = document.querySelector("#view .tabs [aria-current=page]");
  return on ? on.textContent.trim() : null;
};
async function tap(label) {
  const b = [...$("view").querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
const reads = () => [ME, ASSIGNMENTS, POLICIES].map((k) => server.sent(k).length);
// the lesson, its answers sent and held, "<- Back to my training", then Policies; then the answer
async function answeredOnPageLeft(answer, after) {
  const held = deferred();
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [ASSIGNMENTS]: { body: [assignment("assigned")] },
                          [LESSON]: LESSON_BODY, [EXAM]: () => held.promise });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
  document.querySelector('input[name="q0"][value="1"]').checked = true;
  await tap("Submit answers");
  [...$("view").querySelectorAll("a")].find((a) => a.textContent.includes("Back to my training")).click();
  await wait(200);
  await tap("Policies");
  server.on(ASSIGNMENTS, { body: [after] });                        // what the server now has
  held.resolve(answer);
  await wait(3000);
  expect(current()).toBe("Policies");                               // nothing drawn over it (2b)
}

describe("an exam answered once its lesson was left: the next page chosen reads the dashboard again", () => {
  test("passed: \"My training\" read again - the module shown completed", async () => {
    await answeredOnPageLeft(PASSED, assignment("completed", 1));
    const before = reads();
    await tap("My training");
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(current()).toBe("My training");
    expect(text($("empbody"))).toContain("Done");
    expect($("empbody").querySelector('[data-act="Emp.openModule"]')).toBeNull();
  });

  test("not passed (an attempt used): \"My training\" read again", async () => {
    await answeredOnPageLeft(NOT_PASSED, assignment("in_progress"));
    const before = reads();
    await tap("My training");
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(text($("empbody"))).toContain("In progress");
  });

  test("read once only: the page chosen after it draws from what was read", async () => {
    await answeredOnPageLeft(PASSED, assignment("completed", 1));
    await tap("My training");
    const before = reads();
    await tap("Policies");
    expect(reads()).toEqual(before);
  });
});
