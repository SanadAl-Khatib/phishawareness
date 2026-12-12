// Phase 8, the small re-review's A-3 and A-8 (accessibility), with the fifth browser look's B5-4 (MEDIUM - A-8 seen
// at 1440 x 900): two things a person must see could end out of sight. (A-3) a control that has the focus when a toast
// comes over it stayed under the stack - the room and each control's margin act only when a control takes the focus
// (the console scrolls it clear - N1719). (A-8 / B5-4) a refusal said under the control pressed (A-1) landed below the
// window: the alert line at the page's top takes its words a moment after the refusal and, where the browser does not
// anchor the scroll, pushes the page down - "a module with this key already exists" at 910-931 under a 900 px window,
// the focus on "Create module". Now a focused control a toast comes over is scrolled clear of it, and the line under a
// control pressed is brought into view once the refusal is said - each by the least move (none when it is in sight),
// above the toasts and, on a phone, below its bar (their margins); the focus stays where it is. jsdom has no layout:
// where things are is given by the test, and the scroll is the browser's own (scrollIntoView, recorded).
import { CSS, buttonsIn, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/policies": { body: [] },
};
const CREATE = "POST /api/portal/admin/modules";
const TAKEN = "A module with this key already exists.";
let server, page, scrolled;

beforeEach(() => {
  vi.useFakeTimers();
  // the browser's own scroll (jsdom has none): each call - the element, how, and what the alert line said by then
  scrolled = [];
  Element.prototype.scrollIntoView = function scrollIntoView(how) {
    scrolled.push({ el: this, how, alert: document.getElementById("oops").textContent });
  };
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  delete Element.prototype.scrollIntoView;
  vi.useRealTimers();
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const rail = (name) => press([...$("sideNav").querySelectorAll("button")]
  .find((b) => text(b) === name || text(b).startsWith(`${name},`)));
async function press(el) {
  if (!el) throw new Error("nothing to press");
  el.focus();
  el.click();
  await wait(200);
}
async function admin(routes = {}) {
  server = portalServer({ ...READS, ...routes });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function modulesFilled() {
  await rail("Modules");
  $("mKey").value = "onboarding-essentials";
  $("mTitle").value = "Onboarding";
  $("mQ").value = "[]";
}
const createButton = () => buttonsIn($("view")).find((b) => text(b) === "Create module");
// where an element is drawn (jsdom draws nothing): its top and its foot in the window (768 px tall in jsdom)
const at = (el, top, bottom) => { el.getBoundingClientRect = () => ({ top, bottom, height: bottom - top, left: 0,
                                                                         right: 0, width: 0 }); };
const stackAt = (top, height) => at($("toasts"), top, top + height);
// the style sheet's rules - outside every media block, or inside the one named - each [selectors, declarations]
const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
function block(head) {
  const from = plain.indexOf(head);
  expect(from, head).toBeGreaterThan(-1);
  let depth = 0, i = from + head.length - 1;
  for (; i < plain.length; i += 1) {
    depth += plain[i] === "{" ? 1 : plain[i] === "}" ? -1 : 0;
    if (depth === 0) break;
  }
  return plain.slice(from + head.length, i);
}
const rules = (txt) => [...txt.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].split(",").map((s) => s.trim()),
                                                                              m[2].replace(/\s/g, "")]);
const outside = () => plain.replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");
const naming = (txt, sel) => rules(txt).filter(([s]) => s.includes(sel)).map(([, d]) => d).join(";");
const TALL = "@media(max-width:760px) and (min-height:480px){";       // where the phone's bar sticks (A-9, N1132)

describe("the line under the control pressed is in sight once the refusal is said (A56-8, B5-4)", () => {
  test("Create module refused: the line is brought into view - after the alert line has its words, never before",
    async () => {
      await admin({ [CREATE]: { status: 409, body: { detail: TAKEN } } });
      await modulesFilled();
      const button = createButton();
      at(button, 600, 640);                           // in the window when its refusal comes (N1829)
      button.focus();
      button.click();
      await wait(50);                                 // the refusal came; the alert line's words not yet
      expect(scrolled).toEqual([]);
      await wait(200);
      const line = button.nextElementSibling;
      expect(line.classList.contains("refusal-under")).toBe(true);
      expect(scrolled).toHaveLength(1);
      expect(scrolled[0].el).toBe(line);
      expect(scrolled[0].how).toEqual({ block: "nearest" });
      expect(scrolled[0].alert).toBe(TAKEN);         // the push of the alert line is in by then
      expect(document.activeElement).toBe(button);   // the focus stays where it is
    });

  test("the line stops above the toasts (their room) - and, on a phone where the bar sticks, below the bar", () => {
    server = portalServer({});
    expect(naming(outside(), "main #view .refusal-under")).toContain("scroll-margin-bottom:var(--toast-room,0px)");
    const top = naming(block(TALL), "main .refusal-under").match(/scroll-margin-top:(\d+)px/);
    expect(Number(top && top[1])).toBeGreaterThanOrEqual(82);          // the bar at its tallest (78 px) and air
    expect(naming(block(TALL), "main .refusal-under")).toBe(naming(block(TALL), "main button"));   // as the controls
  });

  test("a message with no line under a control (a status, a refusal of a read no press started): nothing is moved",
    async () => {
      await admin();
      page.App.say("Settings saved.");
      page.App.say("The server is busy - try again in a moment.", "alert");
      await wait(300);
      expect(scrolled).toEqual([]);
    });
});

describe("a focused control a toast comes over is scrolled clear of it (A56-3 - the console's N1719)", () => {
  test("the focus in a field under the toast's band: scrolled, by the least move", async () => {
    await admin();
    await modulesFilled();
    const field = $("mTitle");
    field.focus();
    stackAt(600, 146);                                // the room: 768 - 600 + 10 = 178 px
    at(field, 640, 680);
    page.App.toast("Policy published.");
    expect(scrolled.map((s) => [s.el, s.how])).toEqual([[field, { block: "nearest" }]]);
    expect(document.activeElement).toBe(field);
  });

  test("a field only partly under the band (its foot in the 10 px of air above the stack): scrolled", async () => {
    await admin();
    await modulesFilled();
    const field = $("mTitle");
    field.focus();
    stackAt(600, 146);                                // the band begins at 768 - 178 = 590 px
    at(field, 560, 595);
    page.App.toast("Policy published.");
    expect(scrolled.map((s) => s.el)).toEqual([field]);
  });

  test.each([["above the band", 300, 340], ["wholly below the window (scrolled away)", 800, 840]])(
    "the focused field %s: left where it is", async (_, top, bottom) => {
      await admin();
      await modulesFilled();
      const field = $("mTitle");
      field.focus();
      stackAt(600, 146);
      at(field, top, bottom);
      page.App.toast("Policy published.");
      expect(scrolled).toEqual([]);
    });

  test("the focus in the rail, not in the page: left where it is", async () => {
    await admin();
    await modulesFilled();
    const button = [...$("sideNav").querySelectorAll("button")][0];
    button.focus();
    stackAt(600, 146);
    at(button, 640, 680);
    page.App.toast("Policy published.");
    expect(scrolled).toEqual([]);
  });

  test("only a toast that comes: the window resized, or a toast dismissed, moves nothing", async () => {
    await admin();
    await modulesFilled();
    stackAt(600, 146);
    page.App.toast("Module created.");
    page.App.toast("Policy published.");
    const field = $("mTitle");
    field.focus();
    at(field, 640, 680);
    window.dispatchEvent(new Event("resize"));
    $("toasts").querySelector(".toast-x").click();    // the newest's Dismiss, by a pointer
    expect(scrolled).toEqual([]);
  });

  test("a window too short for the stack (in the page's flow - A56-1): nothing covered, nothing moved", async () => {
    await admin();
    await modulesFilled();
    const before = window.matchMedia;
    window.matchMedia = (q) => (q === "(max-height: 480px)"
      ? { matches: true, media: q, addEventListener() {}, removeEventListener() {} } : before(q));
    const field = $("mTitle");
    field.focus();
    stackAt(900, 70);                                 // at the page's end, below the window
    at(field, 740, 800);                              // at the window's foot, partly below it
    page.App.toast("Policy published.");
    expect(scrolled).toEqual([]);
  });
});
