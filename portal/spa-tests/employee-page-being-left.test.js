// The reviewer's R3-F1 (22f2898 - N938 / N939: a choice is taken where it is made): "Back to my training" chooses its
// page when it is pressed, before its reads - and "Submit answers", pressed on the lesson still shown while those reads
// were on their way, took that NEW page as its own: its answer, landing once the training page was drawn, marked answers
// on blocks no longer in the page (a TypeError behind the page's back), said nothing, and left the data current. Now a
// change pressed while another page's choice is still reading is pressed on a page being LEFT: its answer is the
// page-left case whenever it comes - said, the data marked old (a read that began before that answer does not make it
// current again), nothing marked or drawn, nothing thrown. The same press of the employee's other changes: "I have read
// and agree" no longer draws Policies over the page chosen; End is said without reading the lists for a page not
// shown; a two-step change keeps its page - the page chosen meanwhile is given up, so its new codes are shown.
import { deferred, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait, buttonsIn, withF8 }
  from "./harness.js";

const T0 = Date.parse("2026-11-28T09:00:00Z");
const EMP_SESSION = "GET /api/portal/auth/session";
const ME = "GET /api/portal/me";
const ASSIGNMENTS = "GET /api/portal/assignments";
const POLICIES = "GET /api/portal/policies";
const ACK = (id) => `POST /api/portal/policies/${id}/ack`;
const LESSON = "GET /api/portal/assignments/a1";
const EXAM = "POST /api/portal/assignments/a1/exam";
const BEAT = "POST /api/portal/assignments/a1/heartbeat";
const SECURITY = "GET /api/portal/security";
const END = "POST /api/portal/security/sessions/s2/end";
const TWO_STEP = "GET /api/portal/two-step";
const RENEW = "POST /api/portal/two-step/recovery-codes";
const CODES = ["AAAA-BBBB-CC", "DDDD-EEEE-FF", "GGGG-HHHH-JJ", "KKKK-LLLL-MM", "NNNN-PPPP-QQ",
               "RRRR-SSSS-TT", "UUUU-VVVV-WW", "XXXX-YYYY-ZZ", "2222-3333-44", "5555-6666-77"];
const RENEWED = "Your new recovery codes are in use - the earlier ones no longer work.";
const assignment = { id: "a1", status: "assigned", reason: "manual", best_score: 0,
                     module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } };
const lesson = { body: { module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60,
                                   video_embed_url: null, resource_url: null, lesson_html: "<p>Lesson.</p>" },
                         questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }],
                         unlocked: true, watched_seconds: 60 } };
const PASSED = { body: { results: [{ correct_index: 1, explanation: "Hand it in." }], passed: true,
                         restudy_required: false, attempts_left: 2, correct: 1, total: 1, score: 1, pass_threshold: 0.7 } };
const NOT_PASSED = { body: { passed: false, restudy_required: false, attempts_left: 2, correct: 0, total: 1,
                             score: 0, pass_threshold: 0.7 } };
const POLICY = (id, title, acknowledged) => ({ id, title, version: "1.0", body_html: "<p>Text.</p>", file_name: null,
                                              acknowledged,
                                              acknowledged_at: acknowledged ? "2026-11-28T09:00:05+00:00" : null });
const AT = "2026-11-28T08:15:00+00:00";
const LISTS = {
  sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24", signed_in_at: AT,
               last_seen_at: AT }],
  unfinished: [{ id: "s2", browser: null, network: null, started_at: AT }],
  devices: [], sign_ins: [], events: [], wrong_passwords: [],
};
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
  expect(unhandled).toEqual([]);                                     // nothing thrown behind the page's back
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const current = () => document.querySelector("#sideNav [aria-current=page]")?.textContent.trim() ?? null;
const buttons = (label) => buttonsIn($("view")).filter((x) => x.textContent.trim() === label);
async function tap(label) {
  const b = buttons(label)[0];
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
function toasts() {
  const took = [], box = $("toast");
  new MutationObserver(() => took.push(box.textContent)).observe(box, { childList: true, characterData: true,
                                                                       subtree: true });
  return () => took.filter(Boolean);
}
// the "I have read and agree" of the policy titled `title`
const ackOf = (title) => [...$("empbody").querySelectorAll(".card")].find((c) => c.textContent.includes(title))
  .querySelector("button");
const counts = () => [ME, ASSIGNMENTS, POLICIES].map((k) => server.sent(k).length);
async function employee(routes = {}) {
  server = portalServer({ [EMP_SESSION]: session(), ...employeePages(), [ASSIGNMENTS]: { body: [assignment] },
                          [POLICIES]: { body: [POLICY("p1", "Acceptable use", false), POLICY("p2", "Clean desk", false)] },
                          [LESSON]: lesson, [BEAT]: { body: { watched_seconds: 60, unlocked: true } },
                          [SECURITY]: { body: LISTS }, [TWO_STEP]: { body: { recovery_codes_left: 10 } },
                          "GET /api/portal/history": { body: [] }, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(current()).toBe("My training");
}
// the training page's reads from now on held until `gate` is resolved
function readsHeld(gate) {
  server.on(ASSIGNMENTS, async () => { await gate.promise; return { body: [assignment] }; });
}
async function lessonThenBack(gate) {
  $("view").querySelector('[data-act="Emp.openModule"]').click();    // Start: the lesson drawn
  await wait(200);
  expect($("examresult")).not.toBeNull();
  readsHeld(gate);
  [...$("view").querySelectorAll("button")].find((b) => b.textContent.includes("Back to my training")).click();
  await wait(50);
  expect($("examresult")).not.toBeNull();                             // the lesson still shown: its reads on their way
}
function submitAnswers() {
  document.querySelector('input[name="q0"][value="1"]').checked = true;
  buttons("Submit answers")[0].click();
  return wait(50);
}
// `page` drawn with the dashboard's data old: a change answered on it after another page was chosen and this one
// chosen again (the change: p1's acknowledgement)
async function drawnWithDataOld(label) {
  const ack = deferred();
  server.on(ACK("p1"), () => ack.promise);
  await tap("Policies");
  ackOf("Acceptable use").click();
  await wait(50);
  await tap("History");
  if (label !== "History") await tap(label);
  ack.resolve({ body: { acknowledged: true, policy_id: "p1" } });     // a page left: said, the data marked old
  await wait(3_000);
  expect(current()).toBe(label);
}

describe("Submit answers pressed after \"Back to my training\" was chosen", () => {
  test("its pass answered after the training page is drawn: said - nothing marked, nothing thrown, the data old",
    async () => {
      const exam = deferred(), gate = deferred();
      await employee({ [EXAM]: () => exam.promise });
      await lessonThenBack(gate);
      await submitAnswers();
      gate.resolve();
      await wait(400);
      expect(current()).toBe("My training");
      const said = toasts();
      exam.resolve(PASSED);
      await wait(400);
      expect(said()).toEqual([withF8("Module completed!")]);         // the tab's first toast (A56-2, N1959)
      const before = counts();
      await tap("Policies");                                          // the data old: read again
      expect(counts()).toEqual(before.map((n) => n + 1));
    });

  test("... answered BEFORE the training page is drawn: the same - and the reads on their way do not make the data "
    + "current again", async () => {
    const exam = deferred(), gate = deferred();
    await employee({ [EXAM]: () => exam.promise });
    await lessonThenBack(gate);
    await submitAnswers();
    const said = toasts();
    exam.resolve(PASSED);
    await wait(400);
    expect(said()).toEqual([withF8("Module completed!")]);           // the tab's first toast (A56-2, N1959)
    expect(document.querySelectorAll(".choice.correct, .choice.wrong")).toHaveLength(0);   // nothing marked
    expect(text($("examresult"))).toBe("");
    gate.resolve();                                                   // the reads that began before that answer
    await wait(2_000);
    expect(current()).toBe("My training");                            // (and no training page drawn twice later)
    const before = counts();
    await tap("Policies");
    expect(counts()).toEqual(before.map((n) => n + 1));               // still old: read again
  });

  test("not passed: the sentence naming the lesson, with what is left", async () => {
    const exam = deferred(), gate = deferred();
    await employee({ [EXAM]: () => exam.promise });
    await lessonThenBack(gate);
    await submitAnswers();
    gate.resolve();
    await wait(400);
    const said = toasts();
    exam.resolve(NOT_PASSED);
    await wait(400);
    expect(said()).toEqual([withF8("Not passed: USB safety - 0/1 (0%, need 70%). 2 attempts left before you'll "
      + "need to study the lesson again.")]);                         // the tab's first toast (A56-2, N1959)
  });
});

describe("the employee's other changes, pressed on a page still shown once another was chosen", () => {
  test("I have read and agree: said - the page chosen is drawn, not Policies over it; the data old", async () => {
    const ack = deferred(), gate = deferred();
    await employee({ [ACK("p2")]: () => ack.promise });
    await drawnWithDataOld("Policies");
    readsHeld(gate);
    await tap("My training");                                         // its reads on their way
    expect(current()).toBe("Policies");
    ackOf("Clean desk").click();                                      // p2, on the Policies page still shown
    await wait(50);
    gate.resolve();
    await wait(400);
    expect(current()).toBe("My training");
    const said = toasts();
    ack.resolve({ body: { acknowledged: true, policy_id: "p2" } });
    await wait(400);
    expect(said()).toEqual(["Policy acknowledged."]);
    expect(current()).toBe("My training");                            // not Policies drawn over it
    const before = counts();
    await tap("Policies");
    expect(counts()).toEqual(before.map((n) => n + 1));
  });

  test("End: what was done is said - the lists are not read for a page not shown", async () => {
    const end = deferred(), gate = deferred();
    await employee({ [END]: () => end.promise });
    await drawnWithDataOld("Security");
    readsHeld(gate);
    await tap("My training");
    buttons("End")[0].click();
    await wait(50);
    gate.resolve();
    await wait(400);
    expect(current()).toBe("My training");
    const lists = server.sent(SECURITY).length;
    end.resolve({ body: { status: "ended" } });
    await wait(400);
    expect(server.sent(SECURITY)).toHaveLength(lists);
    expect(region("say")).toBe("That sign-in has ended.");
  });

  test("a two-step change keeps its page: the page chosen meanwhile is given up - the new codes are shown", async () => {
    const renew = deferred(), gate = deferred();
    await employee({ [RENEW]: () => renew.promise });
    await drawnWithDataOld("Two-step sign-in");
    readsHeld(gate);
    await tap("My training");                                         // its reads on their way
    await tap("Make new recovery codes");
    const f = document.querySelector("#empbody form input");
    f.value = "123456";
    document.querySelector("#empbody form").dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
    await wait(50);
    gate.resolve();
    await wait(400);
    expect(current()).toBe("Two-step sign-in");                       // not drawn over the change on its way
    renew.resolve({ body: { recovery_codes: CODES } });
    await wait(400);
    expect(document.querySelector("#empbody h2").textContent).toBe("Save your new recovery codes");
    expect([...document.querySelectorAll("#empbody ul.codes li")].map((li) => li.textContent)).toEqual(CODES);
    await tap("I have saved them");
    expect(region("say")).toBe(RENEWED);
    await tap("My training");
    expect(current()).toBe("My training");
  });
});
