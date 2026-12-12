// Phase 8, the portal's accessibility review RP8: a lesson's own content and a policy's, as an administrator wrote
// them. The video's frame is named by the lesson's title (WCAG 4.1.2); a link inside their words is underlined - told
// from them by colour alone it stood at 1.5 : 1 against the text in the dark palette, 2.1 : 1 in the light (1.4.1);
// and what is wider than a phone - a table, preformatted text - scrolls inside the lesson's own box instead of widening
// the page at 320 px (1.4.10), preformatted lines wrapping. The headings inside are shifted when drawn
// (lesson-headings.test.js). jsdom draws nothing: the sheet's rules are read.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const LESSON = "GET /api/portal/assignments/a1";
const BEAT = "POST /api/portal/assignments/a1/heartbeat";
const TITLE = 'USB <b>safety</b> & "you"';
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: TITLE, kind: "remediation", level: 1, description: "A lesson." } }];
const lesson = (video) => ({ body: {
  module: { title: TITLE, kind: "remediation", level: 1, min_seconds: 60, video_embed_url: video, resource_url: null,
            lesson_html: '<p>Read <a href="https://example.org/usb">the rules</a>.</p><pre>a long line</pre>' },
  questions: [], unlocked: true, watched_seconds: 60 } });
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);     // the sheet's tests ask nothing
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
async function openLesson(video) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/assignments": { body: ASSIGNED }, [LESSON]: lesson(video),
                          [BEAT]: { body: { watched_seconds: 60, unlocked: true } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
}

describe("the video (RP8)", () => {
  test("its frame is named by the lesson's title, as text", async () => {
    await openLesson("https://www.youtube-nocookie.com/embed/abc");
    const frames = $("view").querySelectorAll("iframe");
    expect(frames.length).toBe(1);
    expect(frames[0].getAttribute("title")).toBe(`Video: ${TITLE}`);
    expect($("view").querySelector(".videowrap b")).toBeNull();           // the title's markup is words, not markup
  });

  test("a lesson without a video has no frame", async () => {
    await openLesson(null);
    expect($("view").querySelector("iframe")).toBeNull();
    expect($("view").querySelector(".lesson a").textContent).toBe("the rules");
  });
});

describe("the sheet (RP8)", () => {
  const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  const decls = (selector) => [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[1].split(",").map((s) => s.trim()).includes(selector)).map((m) => m[2]).join(";");

  test("a link in a lesson's or a policy's words is underlined - never told by its colour alone", () => {
    expect(decls(".lesson a")).toMatch(/(^|;)\s*text-decoration:\s*underline/);
  });

  test("what is wider than a phone scrolls inside the lesson's own box, which is positioned (N1004)", () => {
    expect(decls(".lesson")).toMatch(/(^|;)\s*overflow-x:\s*auto/);
    expect(decls(".lesson")).toMatch(/(^|;)\s*position:\s*relative/);
  });

  test("preformatted text wraps its lines", () => {
    expect(decls(".lesson pre")).toMatch(/(^|;)\s*white-space:\s*pre-wrap/);
  });
});
