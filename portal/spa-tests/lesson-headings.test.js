// Phase 8, agent D's finding after item 6a, with the portal review's RP8 note on Policies: a lesson's screen starts
// with its h1 (the lesson's title), and the lesson's own content - an administrator's HTML, sanitised by the server -
// opened its sections with h3 (the seeded lessons) or any level: under the h1 a level was skipped (WCAG 1.3.1, a
// screen reader's list of headings). Drawn, the content's headings are shifted: its top level becomes an h2, every
// level it uses keeps its order a step apart, and none is ever more than one below the heading before it. A policy's
// content, under its name's h2 on the Policies page, the same from h3 (Y1). The words, the attributes the server let
// through and the rest of
// the content are kept as they are - nothing of it is parsed again.
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const lesson = (html) => ({ body: {
  module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60, video_embed_url: null,
            resource_url: null, lesson_html: html },
  questions: [{ text: "A found USB stick?", choices: ["Plug it in", "Hand it in"] }], unlocked: true,
  watched_seconds: 60 } });
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
// the headings inside `root`, as [level, words]
const outline = (root) => [...root.querySelectorAll("h1,h2,h3,h4,h5,h6")]
  .map((h) => [Number(h.tagName[1]), h.textContent.trim()]);
async function drawn(html) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/assignments": { body: ASSIGNED }, "GET /api/portal/assignments/a1": lesson(html) });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const start = $("view").querySelector('[data-act="Emp.openModule"]');
  start.click();
  await wait(200);
  return $("view").querySelector(".lesson");
}

test.each([
  ["opens at h1", "<h1>Intro</h1><p>One.</p><h2>Part</h2><h3>Detail</h3>",
   [[2, "Intro"], [3, "Part"], [4, "Detail"]]],
  ["opens at h3, as the seeded lessons", "<h3>Why it matters</h3><p>One.</p><h3>What to do</h3><p>Two.</p>",
   [[2, "Why it matters"], [2, "What to do"]]],
  ["mixes its levels, a gap among them", "<h2>A</h2><h4>B</h4><h3>C</h3><h5>D</h5>",
   [[2, "A"], [3, "B"], [3, "C"], [4, "D"]]],
  ["has a heading below the one before it by two", "<h2>A</h2><h3>B</h3><h2>C</h2><h4>D</h4>",
   [[2, "A"], [3, "B"], [2, "C"], [3, "D"]]],
  ["uses all six levels", "<h1>1</h1><h2>2</h2><h3>3</h3><h4>4</h4><h5>5</h5><h6>6</h6>",
   [[2, "1"], [3, "2"], [4, "3"], [5, "4"], [6, "5"], [6, "6"]]],
])("a lesson that %s: under the screen's h1 its top level is h2, none skipped", async (_, html, expected) => {
  const box = await drawn(html);
  expect(outline($("view")).filter(([level]) => level === 1).map(([, words]) => words)).toEqual(["USB safety remediation"]);
  expect(outline(box)).toEqual(expected);
  const all = outline($("view"));
  all.forEach(([level], i) => { if (i) expect(level).toBeLessThanOrEqual(all[i - 1][0] + 1); });
});

test("what the server let through is kept: the words, the marks inside a heading, its own attributes", async () => {
  const box = await drawn('<h3 id="why" class="section"><em>Why</em> it matters</h3><p id="p1">One <b>two</b>.</p>');
  const h = box.querySelector("h2");
  expect([h.id, h.className, h.innerHTML]).toEqual(["why", "section", "<em>Why</em> it matters"]);
  expect(box.querySelector("#p1").outerHTML).toBe('<p id="p1">One <b>two</b>.</p>');
  expect(box.querySelectorAll("h3")).toHaveLength(0);
});

test("a lesson with no heading, and a lesson already at h2: drawn as they are", async () => {
  expect((await drawn("<p>Only words.</p>")).innerHTML).toBe("<p>Only words.</p>");
  unloadPortal();
  expect(outline(await drawn("<h2>A</h2><h3>B</h3>"))).toEqual([[2, "A"], [3, "B"]]);
});

test("a policy's content under its name's h2 on the Policies page: its top level h3, none skipped", async () => {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/policies": { body: [{ id: "p1", title: "Acceptable use", version: "1.0",
                                                                 body_html: "<h3>Scope</h3><p>All staff.</p><h4>Who</h4>",
                                                                 file_name: null, acknowledged: false,
                                                                 acknowledged_at: null }] } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === "Policies").click();
  await wait(200);
  expect(outline($("view"))).toEqual([[1, "Policies"], [2, "Acceptable use"], [3, "Scope"], [4, "Who"]]);
});
