// Phase 8, RP1 (the portal page's accessibility review, HIGH; older than Phase 8): the knowledge check for a screen
// reader, a colour-blind person and a slow reader. Each question is a group named by its question - a fieldset and its
// legend (a radio was heard as "Plug it in, radio button, 1 of 2", never the question); after a pass the right answer
// and a wrong pick say so in words beside their green and red (the marks were colour only), and an explanation is its
// own words (a stray "i " was read out as a letter); the answers' review stays until the person moves on with a
// button - "Back to my training", or on the last attempt "Study the lesson again" (it was replaced after 1.4 s, the
// last attempt's banner after 2.5 s: WCAG 2.2.1); the result is said - a miss as an alert - and so is the knowledge
// check when it opens; a question left unanswered is named beside the form and the focus goes to it (a 2.6 s toast
// that named nothing). A result answered once the lesson was left keeps its own tests (employee-page-late.test.js).
import { CSS, buttonsIn, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from
  "./harness.js";

const ASSIGNMENTS = "GET /api/portal/assignments";
const LESSON = "GET /api/portal/assignments/a1";
const EXAM = "POST /api/portal/assignments/a1/exam";
const BEAT = "POST /api/portal/assignments/a1/heartbeat";
const QUESTIONS = [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] },
                   { text: "Who may ask for your password?", choices: ["Nobody", "The IT desk"] },
                   { text: "A link in a mail you did not expect?", choices: ["Open it", "Report it"] }];
const lesson = (watched = 60) => ({ body: {
  module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null,
            resource_url: null, lesson_html: "<p>Lesson.</p>" },
  questions: QUESTIONS, unlocked: watched >= 60, watched_seconds: watched } });
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
const result = (more) => ({ body: { correct: 2, total: 3, score: 0.67, pass_threshold: 0.5, attempts_left: 2,
                                    restudy_required: false, passed: false, ...more } });
const PASSED = result({ passed: true, results: [{ correct_index: 1, explanation: "Hand it in, unplugged." },
                                                { correct_index: 0, explanation: "" },
                                                { correct_index: 1, explanation: "Report it." }] });
const MISSED = result({ correct: 0, score: 0 });
const LAST = result({ correct: 0, score: 0, attempts_left: 0, restudy_required: true });
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
// the screen's name: the lesson's title while it is drawn (the rail keeps "My training" marked meanwhile)
const heading = () => text(document.querySelector("#view h1"));
async function employee(routes = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          [ASSIGNMENTS]: { body: ASSIGNED }, [LESSON]: lesson(), ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
async function openLesson() {
  const start = $("view").querySelector('[data-act="Emp.openModule"]');
  start.focus();
  start.click();
  await wait(200);
}
const pick = (q, choice) => { document.querySelector(`input[name="q${q}"][value="${choice}"]`).checked = true; };
const submitButton = () => buttonsIn($("view")).find((b) => b.textContent.trim() === "Submit answers");
async function submit() {
  submitButton().focus();
  submitButton().click();
  await wait(200);
}
// each choice's words after the marks (null: no mark)
const marks = (q) => [...document.querySelectorAll(`[data-q="${q}"] .choice`)].map((ch) => {
  const v = ch.querySelector(".verdict");
  return v ? text(v) : null;
});

test("each question is a group named by its question - its legend, then its own answers", async () => {
  await employee();
  await openLesson();
  const groups = [...$("exam").children];
  expect(groups.map((g) => g.tagName)).toEqual(["FIELDSET", "FIELDSET", "FIELDSET"]);
  groups.forEach((g, i) => {
    expect(g.firstElementChild.tagName).toBe("LEGEND");
    expect(text(g.firstElementChild)).toBe(`${i + 1}. ${QUESTIONS[i].text}`);
    expect([...g.querySelectorAll('input[type="radio"]')].map((r) => [r.name, r.closest("label").textContent.trim()]))
      .toEqual(QUESTIONS[i].choices.map((c) => [`q${i}`, c]));
  });
});

test("after a pass the right answer and a wrong pick say so in words - their signs unseen; an explanation as written",
  async () => {
    await employee({ [EXAM]: PASSED });
    await openLesson();
    pick(0, 0); pick(1, 0); pick(2, 1);
    await submit();
    expect(marks(0)).toEqual(["✗ Your answer - not right", "✓ Right answer"]);
    expect(marks(1)).toEqual(["✓ Right answer", null]);
    expect(marks(2)).toEqual([null, "✓ Right answer"]);
    for (const sign of document.querySelectorAll(".verdict > span")) {
      expect([sign.textContent, sign.getAttribute("aria-hidden")]).toEqual([sign.textContent === "✗" ? "✗" : "✓", "true"]);
    }
    expect(document.querySelectorAll(".verdict > span")).toHaveLength(4);
    // green and red stay - beside the words
    expect([...document.querySelectorAll(".choice.correct")]).toHaveLength(3);
    expect([...document.querySelectorAll(".choice.wrong")]).toHaveLength(1);
    expect([...document.querySelectorAll("#exam .explain")].map((e) => e.textContent))
      .toEqual(["Hand it in, unplugged.", "Report it."]);
  });

test("a pass stays on the screen until the person moves on: said, \"Back to my training\" focused there", async () => {
  await employee({ [EXAM]: PASSED });
  await openLesson();
  pick(0, 0); pick(1, 0); pick(2, 1);
  await submit();
  await wait(10_000);                                                 // far past the 1.4 s it had
  expect(heading()).toContain("USB safety");                          // still the lesson, its review drawn
  expect(document.querySelector(".choice.correct")).not.toBeNull();
  expect(region("say")).toBe("Passed - 2/3 (67%, need 50%). Nice work - the right answers are marked above.");
  expect(region("toast")).toBe("");
  const next = $("exam-next");
  expect([text(next), document.activeElement]).toEqual(["Back to my training", next]);
  expect(submitButton()).toBeUndefined();                             // a passed check is not sent again
  const reads = server.sent("GET /api/portal/me").length;
  next.click();
  await wait(200);
  expect(heading()).toBe("My training");
  expect(server.sent("GET /api/portal/me")).toHaveLength(reads + 1);  // read again: the module is done
});

test("a miss is said as an alert, and the form stays to try again - the focus on its button", async () => {
  await employee({ [EXAM]: MISSED });
  await openLesson();
  pick(0, 0); pick(1, 1); pick(2, 0);
  await submit();
  expect(region("oops")).toBe("Not passed - 0/3 (0%, need 50%). 2 attempts left before you'll need to study the "
    + "lesson again. The right answers are shown once you pass.");
  expect(text($("examresult"))).toContain("Not passed - 0/3 (0%, need 50%).");
  expect(document.activeElement).toBe(submitButton());
  expect($("exam-next")).toBeNull();
});

test("the last attempt is said as an alert; \"Study the lesson again\" opens it - nothing opens by itself", async () => {
  await employee({ [EXAM]: LAST });
  await openLesson();
  pick(0, 0); pick(1, 1); pick(2, 0);
  await submit();
  const lessons = server.sent(LESSON).length;
  await wait(10_000);                                                 // far past the 2.5 s it had
  expect(server.sent(LESSON)).toHaveLength(lessons);
  expect(region("oops")).toBe("Not passed - 0/3 (0%, need 50%). That was the last attempt for now - please study "
    + "the lesson again before retrying. The right answers are shown once you pass.");
  const again = $("exam-next");
  expect([text(again), document.activeElement]).toEqual(["Study the lesson again", again]);
  expect(submitButton()).toBeUndefined();
  again.click();
  await wait(200);
  expect(server.sent(LESSON)).toHaveLength(lessons + 1);
});

test("the knowledge check is said when it opens - not when the lesson is drawn with it open", async () => {
  await employee({ [LESSON]: lesson(0), [BEAT]: { body: { watched_seconds: 60, unlocked: true } } });
  await openLesson();
  expect($("examcard").classList.contains("hidden")).toBe(false);
  expect(region("say")).toBe("Lesson complete - the knowledge check is open below.");
  unloadPortal();
  await employee();
  await openLesson();
  expect(region("say")).toBe("");
});

test("a question left unanswered is named beside the form and takes the focus - nothing is sent", async () => {
  await employee({ [EXAM]: PASSED });
  await openLesson();
  pick(0, 1);
  await submit();
  const line = $("exam-error");
  expect([line.textContent, line.getAttribute("role"), $("examcard").contains(line)])
    .toEqual(["Questions 2 and 3 have no answer yet.", "alert", true]);
  expect(document.activeElement).toBe(document.querySelector('input[name="q1"]'));
  pick(1, 0);
  await submit();
  expect(line.textContent).toBe("Question 3 has no answer yet.");
  expect(document.activeElement).toBe(document.querySelector('input[name="q2"]'));
  document.querySelector('input[name="q0"]:checked').checked = false;
  document.querySelector('input[name="q1"]:checked').checked = false;
  await submit();
  expect(line.textContent).toBe("Questions 1, 2 and 3 have no answer yet.");
  expect(server.sent(EXAM)).toHaveLength(0);
  expect(region("toast")).toBe("");
  pick(0, 0); pick(1, 0); pick(2, 1);
  await submit();
  expect(line.textContent).toBe("");                                  // answered: the line is emptied, they go
  expect(server.sent(EXAM)).toHaveLength(1);
});

test("the style sheet: a question never wider than its card; the form's alert line never leaves the page", () => {
  // a fieldset is as wide as its widest word by default - at 320 px that pushes the page sideways (1.4.10)
  expect(CSS).toMatch(/\nfieldset\.question\{min-width:0;/);
  expect(CSS).toMatch(/\nfieldset\.question legend\{float:left;width:100%;/);          // the question inside the card
  // an empty line keeps its place in the accessibility tree (no display:none), so its words are read when they come
  expect(CSS).not.toMatch(/#exam-error[^{]*\{[^}]*display:\s*none/);
  expect(CSS).toMatch(/\n#exam-error:empty\{margin:0\}/);
});
