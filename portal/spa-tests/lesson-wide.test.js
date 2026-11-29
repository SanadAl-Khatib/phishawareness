// Phase 8, the manager's RP8b (after RP8): a lesson's or a policy's own content that is wider than its box - a table
// on a phone - scrolls inside the box (RP8). The keyboard must reach that scroll in every browser - Safari puts no
// scrolling box in the Tab order of its own - so, as each table's box of the portal's, it is then a Tab stop and a
// region named by what it belongs to: the lesson's title, the policy's name. Only while what it holds is wider:
// measured when it is drawn, when the window's width changes, when the rail folds or opens, and when the page's fonts
// have come; a lesson that fits has no Tab stop that leads nowhere. A box with the focus keeps its stop until the
// focus leaves it. And a long word breaks instead of widening the box: only a table - two-dimensional, WCAG 1.4.10's
// exception - can. jsdom lays nothing out: the boxes' widths are given here; the browser check measures them.
import { CSS, deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 2, description: "A lesson." } }];
const LESSON = { body: {
  module: { title: "USB safety", kind: "remediation", level: 2, min_seconds: 60, video_embed_url: null, resource_url: null,
            lesson_html: "<table><tr><td>a wide table</td></tr></table>" },
  questions: [], unlocked: true, watched_seconds: 60 } };
const POLICIES = [{ id: "p1", title: "Acceptable use", version: "1.0", body_html: "<table><tr><td>x</td></tr></table>",
                    file_name: null, acknowledged: false, acknowledged_at: null }];
let server, size;

// the widths a browser would measure: what a lesson's box holds against what it shows - set per test
function measured(scroll, client) {
  size = { scroll, client };
}
const own = (el) => el.classList && el.classList.contains("lesson");
beforeEach(() => {
  vi.useFakeTimers();
  measured(0, 0);
  Object.defineProperty(HTMLElement.prototype, "scrollWidth", { configurable: true,
                                                                get() { return own(this) ? size.scroll : 0; } });
  Object.defineProperty(HTMLElement.prototype, "clientWidth", { configurable: true,
                                                                get() { return own(this) ? size.client : 0; } });
});
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = undefined;
  unloadPortal();
  delete HTMLElement.prototype.scrollWidth;
  delete HTMLElement.prototype.clientWidth;
  delete document.fonts;
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const box = () => $("view").querySelector(".lesson");
const stop = (el) => [el.getAttribute("tabindex"), el.getAttribute("role")];
const nameOf = (el) => document.getElementById(el.getAttribute("aria-labelledby")).textContent.trim();
async function employee(routes = {}) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/assignments": { body: ASSIGNED },
                          "GET /api/portal/assignments/a1": LESSON, "GET /api/portal/policies": { body: POLICIES },
                          ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return page;
}
async function lesson() {
  await employee();
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
}

describe("a lesson's box while what it holds is wider than it (RP8b)", () => {
  test("a Tab stop and a region named by the lesson's title - not its kind's pill", async () => {
    measured(600, 280);
    await lesson();
    expect(stop(box())).toEqual(["0", "region"]);
    expect(nameOf(box())).toBe("USB safety");
  });

  test("a lesson that fits: no Tab stop, no region, no name", async () => {
    measured(280, 280);
    await lesson();
    expect(stop(box())).toEqual([null, null]);
    expect(box().hasAttribute("aria-labelledby")).toBe(false);
  });

  test("the window widens: the stop goes; it narrows again: the stop is back", async () => {
    measured(600, 280);
    await lesson();
    measured(800, 800);
    window.dispatchEvent(new Event("resize"));
    expect(stop(box())).toEqual([null, null]);
    measured(600, 280);
    window.dispatchEvent(new Event("resize"));
    expect(stop(box())).toEqual(["0", "region"]);
  });

  test("the rail folds or opens - the page's column changes its width: measured again", async () => {
    measured(600, 600);
    await lesson();
    expect(stop(box())).toEqual([null, null]);
    measured(600, 300);
    window.PortalPrefs.chooseFold(true);
    expect(stop(box())).toEqual(["0", "region"]);
    measured(600, 600);
    window.PortalPrefs.chooseFold(false);
    expect(stop(box())).toEqual([null, null]);
  });

  test("the page's fonts come once the lesson is drawn: measured again", async () => {
    const fonts = deferred();
    Object.defineProperty(document, "fonts", { configurable: true, value: { ready: fonts.promise } });
    measured(280, 280);
    await lesson();
    expect(stop(box())).toEqual([null, null]);
    measured(600, 280);                                   // the text's own face is wider than the one shown first
    fonts.resolve();
    await wait(0);
    expect(stop(box())).toEqual(["0", "region"]);
  });

  test("with the focus on it, it stays a stop while it fits - until the focus leaves it", async () => {
    measured(600, 280);
    await lesson();
    box().focus();
    measured(800, 800);
    window.dispatchEvent(new Event("resize"));
    expect([stop(box()), document.activeElement]).toEqual([["0", "region"], box()]);
    $("themeBtn").focus();
    expect(stop(box())).toEqual([null, null]);
  });
});

describe("a policy's box (RP8b)", () => {
  test("wider than it: a Tab stop and a region named by the policy's name", async () => {
    measured(600, 280);
    await employee();
    $("sideNav").querySelector(`[data-args='["policies"]']`).click();
    await wait(200);
    expect(stop(box())).toEqual(["0", "region"]);
    expect(nameOf(box())).toBe("Acceptable use");
  });
});

test("a long word breaks rather than widen the box: only a table can (the sheet)", () => {
  const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
  const lesson = [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[1].split(",").map((s) => s.trim()).includes(".lesson")).map((m) => m[2]).join(";");
  expect(lesson).toMatch(/(^|;)\s*overflow-wrap:\s*break-word/);
});
