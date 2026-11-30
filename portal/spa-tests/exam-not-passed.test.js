// Phase 8, KC1 = N1141 (the user's answer of 30 Nov: "Keep, and say why"): the knowledge check keeps its rule - the
// answers' review is earned by passing (the portal's audit H4: the server hands the right answers and their
// explanations out only once the module is passed) - and a miss now says why nothing is marked: ONE sentence more in
// its words, "The right answers are shown once you pass." Nothing else of a failed attempt changes: no answer is
// marked, no explanation drawn - the questions stay as they were, to be tried again. A result answered once the lesson
// was left keeps its own words and tests (employee-page-late.test.js): its toast names the lesson, not a form.
import { buttonsIn, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const ASSIGNMENTS = "GET /api/portal/assignments";
const LESSON = "GET /api/portal/assignments/a1";
const EXAM = "POST /api/portal/assignments/a1/exam";
const QUESTIONS = [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] },
                   { text: "Who may ask for your password?", choices: ["Nobody", "The IT desk"] },
                   { text: "A link in a mail you did not expect?", choices: ["Open it", "Report it"] }];
const lesson = { body: {
  module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null,
            resource_url: null, lesson_html: "<p>Lesson.</p>" },
  questions: QUESTIONS, unlocked: true, watched_seconds: 60 } };
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
// the server's answers, as `submit_exam` gives them: a miss has no `results` (H4)
const result = (more) => ({ body: { correct: 0, total: 3, score: 0, pass_threshold: 0.5, attempts_left: 2,
                                    restudy_required: false, passed: false, ...more } });
const MISSED = result({});
const LAST = result({ attempts_left: 0, restudy_required: true });
const PASSED = { body: { correct: 3, total: 3, score: 1, pass_threshold: 0.5, passed: true,
                         results: [{ correct_index: 1, explanation: "Hand it in, unplugged." },
                                   { correct_index: 0, explanation: "" },
                                   { correct_index: 1, explanation: "Report it." }] } };
const WHY = "The right answers are shown once you pass.";
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function atTheCheck(answer) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          [ASSIGNMENTS]: { body: ASSIGNED }, [LESSON]: lesson, [EXAM]: answer });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
  for (const [q, c] of [[0, 0], [1, 1], [2, 0]]) document.querySelector(`input[name="q${q}"][value="${c}"]`).checked = true;
}
const questions = () => [...document.querySelectorAll("#exam [data-q]")].map((q) => q.outerHTML);
async function submit() {
  const button = buttonsIn($("view")).find((b) => b.textContent.trim() === "Submit answers");
  button.focus();
  button.click();
  await wait(200);
}

describe("a miss says why no answer is marked - one sentence more (N1141)", () => {
  test("attempts left: the score, the attempts, then why - said as an alert and shown under the form", async () => {
    await atTheCheck(MISSED);
    await submit();
    const said = "Not passed - 0/3 (0%, need 50%). 2 attempts left before you'll need to study the lesson again. " + WHY;
    expect(region("oops")).toBe(said);
    expect(text($("examresult"))).toBe(`✗ ${said}`);
  });

  test("the last attempt: the same sentence after it", async () => {
    await atTheCheck(LAST);
    await submit();
    expect(region("oops")).toBe("Not passed - 0/3 (0%, need 50%). That was the last attempt for now - please study "
      + "the lesson again before retrying. " + WHY);
  });

  test("a pass says nothing of it: its answers are marked", async () => {
    await atTheCheck(PASSED);
    await submit();
    expect(region("say")).toBe("Passed - 3/3 (100%, need 50%). Nice work - the right answers are marked above.");
    expect(text($("examresult"))).not.toContain(WHY);
  });
});

describe("nothing else of a failed attempt changes (H4)", () => {
  test.each([["attempts left", MISSED], ["the last attempt", LAST]])("%s: no answer is marked and no explanation drawn - the questions as they were", async (_, answer) => {
    await atTheCheck(answer);
    const before = questions();
    await submit();
    expect(questions()).toEqual(before);
    expect(document.querySelectorAll("#exam .correct, #exam .wrong, #exam .verdict, #exam .explain")).toHaveLength(0);
  });
});
