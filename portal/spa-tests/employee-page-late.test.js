// F1 point 2b (Phase 7b's Gate 2; the manager's call after point 10b - FX132's rule on the employee's side): an
// answer is DRAWN only while the page that asked is still the one shown. On the employee's dashboard nothing told a
// page left from the page shown: "I have read and agree" answered on another page read and drew the Policies page over
// it; "Submit answers" answered once the lesson was left threw a TypeError (it marked answers on a lesson no longer
// drawn) and its pass drew the training page 1.4 s later wherever the person was; a lesson ("Start") answered late drew
// over the page chosen meanwhile; History's, the Security page's and the two-step section's failed reads were said on
// another page; a heartbeat answered late counted as a lost connection; End that went through read the Security lists
// for a page not shown. Now each takes its page where it asks, and draws, marks, says (a failure) or starts later only
// while that page is shown; what a change did is still said (the policy acknowledged, the lesson's result).
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const ACK = "POST /api/portal/policies/p1/ack";
const LESSON = (id) => `GET /api/portal/assignments/${id}`;
const EXAM = "POST /api/portal/assignments/a1/exam";
const BEAT = "POST /api/portal/assignments/a1/heartbeat";
const HISTORY = "GET /api/portal/history";
const SECURITY = "GET /api/portal/security";
const END = "POST /api/portal/security/sessions/s2/end";
const TWO_STEP = "GET /api/portal/two-step";
const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const assignment = (id, title) => ({ id, status: "assigned", reason: "manual", best_score: 0,
                                     module: { title, kind: "remediation", level: 1, description: "A lesson." } });
const ASSIGNED = [assignment("a1", "USB safety"), assignment("a2", "Phishing basics")];
const lesson = (title, watched = 60) => ({ body: {
  module: { title, kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null, resource_url: null,
            lesson_html: "<p>Lesson.</p>" },
  questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }],
  unlocked: watched >= 60, watched_seconds: watched } });
const POLICY = (acknowledged) => ({ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<p>Text.</p>",
                                    file_name: null, acknowledged,
                                    acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
const AT = "2026-11-28T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [], sign_ins: [], events: [], wrong_passwords: [],
};
const PASSED = { body: { results: [{ correct_index: 1, explanation: "Hand it in." }], passed: true,
                         restudy_required: false, attempts_left: 2, correct: 1, total: 1, score: 1,
                         pass_threshold: 0.7 } };
const NOT_PASSED = { body: { passed: false, restudy_required: false, attempts_left: 2, correct: 0, total: 1,
                             score: 0, pass_threshold: 0.7 } };
const RESTUDY = { body: { passed: false, restudy_required: true, attempts_left: 0, correct: 0, total: 1, score: 0,
                          pass_threshold: 0.7 } };
let server, page, unhandled;

const TZ = process.env.TZ;
const onUnhandled = (reason) => { unhandled.push(String(reason)); };
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  unhandled = [];
  process.on("unhandledRejection", onUnhandled);
});
afterEach(() => {
  process.off("unhandledRejection", onUnhandled);
  expect(unhandled).toEqual([]);                                     // no TypeError behind the page's back
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
// the page drawn: its h1's own words - a dashboard page's name, a lesson's title (without its kind's pill). Not the
// rail's mark, which says less than it seems: since Phase 8's item 5b (the pages in the rail) it keeps "My training"
// marked while a lesson is drawn (D2's finding: the checks that leaned on it held less than they read)
const current = () => {
  const h = $("view").querySelector("h1");
  return h ? h.firstChild.textContent.trim() : null;
};
const button = (label, root = $("view")) => buttonsIn(root).find((x) => x.textContent.trim() === label);
async function tap(label, root) {
  const b = button(label, root);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
// every text the status line, the alert line and the toast take from now on
function heard() {
  const took = [];
  for (const id of ["say", "oops", "toast"]) {
    const box = $(id);
    new MutationObserver(() => took.push(`${id}: ${box.textContent}`))
      .observe(box, { childList: true, characterData: true, subtree: true });
  }
  return () => took.filter((t) => !t.endsWith(": "));
}
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [ASSIGNMENTS]: { body: ASSIGNED },
                          [POLICIES]: { body: [POLICY(false)] }, [LESSON("a1")]: lesson("USB safety"),
                          [LESSON("a2")]: lesson("Phishing basics"), [SECURITY]: { body: LISTS },
                          [TWO_STEP]: { body: { recovery_codes_left: 8 } }, [HISTORY]: { body: [] }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(current()).toBe("My training");
}
const reads = () => [ME, ASSIGNMENTS, POLICIES].map((k) => server.sent(k).length);
const startButtons = () => [...$("view").querySelectorAll('[data-act="Emp.openModule"]')];
async function start(i) {
  const b = startButtons()[i];
  b.focus();
  b.click();
  await wait(200);
}
async function backToTraining() {
  [...$("view").querySelectorAll("button")].find((b) => b.textContent.includes("Back to my training")).click();
  await wait(200);
}
async function answerAndSubmit() {
  document.querySelector('input[name="q0"][value="1"]').checked = true;
  await tap("Submit answers");
}

describe("I have read and agree, answered on another page", () => {
  test("its yes: said, nothing read or drawn there - the Policies page read again when it is chosen", async () => {
    const held = deferred();
    await employee({ [ACK]: () => held.promise });
    await tap("Policies");
    await tap("I have read and agree");
    await tap("My training");
    const before = reads(), said = heard(), focus = document.activeElement;
    server.on(POLICIES, { body: [POLICY(true)] });
    held.resolve({ body: { status: "acknowledged" } });
    await wait(400);
    expect(said()).toEqual([`toast: ${withF8("Policy acknowledged.")}`]);   // the tab's first toast (A56-2, N1959)
    expect(current()).toBe("My training");                            // the page chosen stays
    expect(document.activeElement).toBe(focus);
    expect(reads()).toEqual(before);                                  // nothing read for the page left
    await tap("Policies");                                            // the page chosen next: read again first
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(current()).toBe("Policies");
    expect(button("I have read and agree")).toBeUndefined();
    expect(text($("empbody"))).toContain("Acknowledged");
  });

  test("its yes on its own page: said, and the Policies page read and drawn again (as before)", async () => {
    await employee({ [ACK]: { body: { status: "acknowledged" } } });
    await tap("Policies");
    server.on(POLICIES, { body: [POLICY(true)] });
    const before = reads(), said = heard();
    await tap("I have read and agree");
    await wait(200);
    expect(said()).toEqual([`toast: ${withF8("Policy acknowledged.")}`]);   // the tab's first toast (A56-2, N1959)
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(current()).toBe("Policies");
    expect(text($("empbody"))).toContain("Acknowledged");
  });

  test("the next page drawn after a yes on a page left reads the dashboard once only", async () => {
    const held = deferred();
    await employee({ [ACK]: () => held.promise });
    await tap("Policies");
    await tap("I have read and agree");
    await tap("My training");
    held.resolve({ body: { status: "acknowledged" } });
    await wait(400);
    const before = reads();
    await tap("Security");
    await tap("Policies");
    expect(reads()).toEqual(before.map((n) => n + 1));                // once, at the first page chosen
  });
});

describe("Submit answers, answered once the lesson was left", () => {
  async function leftLesson(answer) {
    const held = deferred();
    await employee({ [EXAM]: () => held.promise });
    await start(0);
    await answerAndSubmit();
    await backToTraining();
    await tap("Policies");
    const before = reads(), lessons = server.sent(LESSON("a1")).length, said = heard();
    held.resolve(answer);
    await wait(3000);                                                 // past both delays (1.4 s, 2.5 s)
    expect(current()).toBe("Policies");                               // nothing drawn over the page chosen
    expect(reads()).toEqual(before);
    expect(server.sent(LESSON("a1"))).toHaveLength(lessons);
    return said();
  }
  // (each the tab's first toast: heard with how to reach its Dismiss - A56-2, N1959)
  test("passed: the pass's toast, nothing marked or drawn, the training page not drawn later", async () => {
    expect(await leftLesson(PASSED)).toEqual([`toast: ${withF8("Module completed!")}`]);
  });
  test("not passed: a sentence naming the lesson, with what is left", async () => {
    expect(await leftLesson(NOT_PASSED)).toEqual([
      `toast: ${withF8("Not passed: USB safety - 0/1 (0%, need 70%). 2 attempts left before you'll need to study "
        + "the lesson again.")}`]);
  });
  test("the last attempt: the sentence naming the lesson, and the lesson not opened again later", async () => {
    expect(await leftLesson(RESTUDY)).toEqual([
      `toast: ${withF8("Not passed: USB safety - 0/1 (0%, need 70%). That was the last attempt for now - please "
        + "study the lesson again before retrying.")}`]);
  });

  // since RP1 (WCAG 2.2.1) the result stays until the person moves on - by its button, no longer by a timer
  test("passed on its own page: marked, the result shown and said, the training page when it is chosen", async () => {
    await employee({ [EXAM]: PASSED });
    await start(0);
    const before = reads(), said = heard();
    await answerAndSubmit();
    expect(text($("examresult"))).toContain("Passed - 1/1 (100%, need 70%).");
    expect(document.querySelector('[data-q="0"] .choice.correct')).not.toBeNull();
    expect(said()).toEqual(["say: Passed - 1/1 (100%, need 70%). Nice work - the right answers are marked above."]);
    await wait(1400);
    expect(reads()).toEqual(before);
    await tap("Back to my training");
    expect(reads()).toEqual(before.map((n) => n + 1));
    expect(current()).toBe("My training");
  });
  test("the last attempt on its own page: the lesson opened again when \"Study the lesson again\" is chosen",
    async () => {
      await employee({ [EXAM]: RESTUDY });
      await start(0);
      await answerAndSubmit();
      const lessons = server.sent(LESSON("a1")).length;
      expect(text($("examresult"))).toContain("That was the last attempt for now");
      await wait(2500);
      expect(server.sent(LESSON("a1"))).toHaveLength(lessons);
      await tap("Study the lesson again");
      expect(server.sent(LESSON("a1"))).toHaveLength(lessons + 1);
    });
  test("the last attempt on its own page, then left: the lesson is not opened over the page chosen",
    async () => {
      await employee({ [EXAM]: RESTUDY });
      await start(0);
      await answerAndSubmit();
      await backToTraining();
      await tap("Policies");
      const lessons = server.sent(LESSON("a1")).length;
      await wait(3000);
      expect(current()).toBe("Policies");
      expect(server.sent(LESSON("a1"))).toHaveLength(lessons);
    });
  test("passed on its own page, then left: the training page is not drawn over the page chosen",
    async () => {
      await employee({ [EXAM]: PASSED });
      await start(0);
      await answerAndSubmit();
      await backToTraining();
      await tap("Policies");
      const before = reads();
      await wait(2000);
      expect(current()).toBe("Policies");
      expect(reads()).toEqual(before);
    });
});

describe("a lesson (Start), answered late", () => {
  test("another page chosen meanwhile: the lesson is not drawn, and no heartbeat starts", async () => {
    const held = deferred();
    await employee({ [LESSON("a1")]: () => held.promise });
    await start(0);
    await tap("Policies");
    const said = heard();
    held.resolve(lesson("USB safety", 0));                            // unwatched: it would start heartbeats
    await wait(4000);
    expect(current()).toBe("Policies");
    expect(server.sent(BEAT)).toHaveLength(0);
    expect(said()).toEqual([]);
  });
  test("its refusal on a page left is not said", async () => {
    const held = deferred();
    await employee({ [LESSON("a1")]: () => held.promise });
    await start(0);
    await tap("Policies");
    const said = heard();
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([]);
  });
  test("Start, then Start on another: the later one is drawn - the first one's late answer draws nothing",
    async () => {
      const held = deferred();
      await employee({ [LESSON("a1")]: () => held.promise });
      await start(0);
      await start(1);
      expect(text($("view").querySelector("h1"))).toContain("Phishing basics");
      held.resolve(lesson("USB safety"));
      await wait(400);
      expect(text($("view").querySelector("h1"))).toContain("Phishing basics");
    });
  test("its refusal on its own page: said (as before - in the alert line since item 5)", async () => {
    await employee({ [LESSON("a1")]: BUSY });
    const said = heard();
    await start(0);
    expect(said()).toEqual([`oops: ${BUSY_WORDS}`]);
  });
});

describe("the lesson's heartbeat, answered once the lesson was left", () => {
  // two heartbeats refused, the third held; the lesson left; then the third's answer
  async function thirdBeatLate(answer) {
    const held = deferred();
    await employee({ [LESSON("a1")]: lesson("USB safety", 0), [BEAT]: [BUSY, BUSY, () => held.promise] });
    await start(0);                                                   // beat 1 (refused) at once
    await wait(3000);                                                 // beat 2 (refused)
    await wait(3000);                                                 // beat 3, held
    expect(server.sent(BEAT)).toHaveLength(3);
    const shown = $("dwelltxt");                                      // the lesson's own line
    expect(shown.textContent).toBe("0/60s");
    await backToTraining();
    const said = heard();
    held.resolve(answer);
    await wait(400);
    return { said: said(), shown };
  }
  test("a refusal: not counted as a third lost beat - nothing said on the page chosen", async () => {
    const { said } = await thirdBeatLate(BUSY);
    expect(said).toEqual([]);                                         // was: "Lesson timer paused - connection lost..."
    expect(current()).toBe("My training");
  });
  test("an answer: nothing drawn for the lesson that was left", async () => {
    const { said, shown } = await thirdBeatLate({ body: { watched_seconds: 60, unlocked: true } });
    expect(shown.textContent).toBe("0/60s");                          // its line not written to any more
    expect(said).toEqual([]);
  });
  test("on its own page, three refused heartbeats: the timer pauses and says so (as before)", async () => {
    await employee({ [LESSON("a1")]: lesson("USB safety", 0), [BEAT]: BUSY });
    await start(0);
    const said = heard();
    await wait(6200);
    // since RP4 in the message line, which stays (messages-stay.test.js) - no longer a toast
    expect(said()).toEqual(["oops: Lesson timer paused - connection lost. Reopen the lesson to continue."]);
  });
});

test("History's list answered once History was left: nothing drawn for it", async () => {
  const held = deferred();
  await employee({ [HISTORY]: () => held.promise });
  await tap("History");
  const left = $("empbody");                                          // History's own body, "Loading..."
  await tap("My training");
  held.resolve({ body: [{ module: "USB safety", score: 1, passed: true, attempted_at: AT }] });
  await wait(400);
  expect(text(left)).toBe("Loading...");                              // not written to any more
  expect(current()).toBe("My training");
});

describe("a page's read that fails once the page was left: not said there", () => {
  const READS = [
    // since RP4 said under its page's h1, as the Security page's (failed-reads.test.js) - no longer a toast
    ["History", "History", HISTORY, `oops: Could not load your training history: ${BUSY_WORDS}`],
    ["the Security page's lists", "Security", SECURITY, `oops: Could not load your sign-ins: ${BUSY_WORDS}`],
    ["the two-step section's count", "Two-step sign-in", TWO_STEP,
     `oops: Could not check your recovery codes: ${BUSY_WORDS}`],
  ];
  test.each(READS)("%s", async (_, label, key) => {
    const held = deferred();
    await employee({ [key]: () => held.promise });
    await tap(label);
    await tap("My training");
    const said = heard(), focus = document.activeElement;
    held.resolve(BUSY);
    await wait(400);
    expect(said()).toEqual([]);
    expect(current()).toBe("My training");
    expect(document.activeElement).toBe(focus);
  });
  test.each(READS)("%s on its own page: said (as before)", async (_, label, key, words) => {
    await employee({ [key]: BUSY });
    const said = heard();
    await tap(label);
    await wait(200);
    expect(said()).toEqual([words]);
  });
});

describe("End that went through, answered once the Security page was left", () => {
  test("what was done is said (as before) - the Security lists are not read for a page not shown", async () => {
    const held = deferred();
    await employee({ [END]: () => held.promise });
    await tap("Security");
    await tap("End");
    await tap("My training");
    const lists = server.sent(SECURITY).length, said = heard();
    held.resolve({ body: { status: "ended" } });
    await wait(400);
    expect(said()).toEqual(["say: That sign-in has ended."]);
    expect(server.sent(SECURITY)).toHaveLength(lists);
  });
  test("on its own page: the lists read again, what was done said (as before)", async () => {
    await employee({ [END]: { body: { status: "ended" } } });
    await tap("Security");
    const lists = server.sent(SECURITY).length;
    await tap("End");
    await wait(200);
    expect(server.sent(SECURITY)).toHaveLength(lists + 1);
    expect(region("say")).toBe("That sign-in has ended.");
  });
});
