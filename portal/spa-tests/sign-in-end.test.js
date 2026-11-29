// Phase 8, N1001 (the manager's call; it answers the portal's accessibility review, RP13): the sign-in's end -
// "Sign-in ends by 17:00 at the latest" - is never out of sight. The rail's account block says it as before; the
// folded rail shows its time alone - the address and the words around the time are clipped for the eye, never
// removed, so a screen reader still hears the whole sentence; on a phone the phone bar says it on a line of its
// own, as the account block is in the closed drawer. At any one time only one of the two is in reach of a screen
// reader: the closed drawer is inert, and the open drawer makes the phone bar inert. Signed out: neither says
// anything. jsdom has no layout: what the style sheet clips and draws is read from the sheet itself.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const SENTENCE = /^Sign-in ends by (\d\d:\d\d) at the latest$/;
const parts = (el) => [...el.children].map((c) => [c.className, c.textContent]);
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);     // the style sheet's tests ask nothing
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
async function signedIn(mode, routes = {}, options = {}) {
  server = portalServer(mode === "employee"
    ? { "GET /api/portal/auth/session": session(), ...employeePages(), ...routes }
    : { "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test", role: "org_admin",
                                                       tenant_id: "t1" }),
        "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  const page = loadPortal(options);
  page.App.boot();
  page.App.enter(mode);
  await wait(200);
  return page;
}
function shown() {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));
  delete document.visibilityState;
}
// a CSS block's text by its head, e.g. "@media(min-width:761px){" - the rules inside it, comments dropped
function block(head) {
  const text = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  const at = text.indexOf(head);
  expect(at, head).toBeGreaterThan(-1);
  let depth = 0, i = at + head.length - 1;
  for (; i < text.length; i += 1) {
    depth += text[i] === "{" ? 1 : text[i] === "}" ? -1 : 0;
    if (depth === 0) break;
  }
  return text.slice(at + head.length, i);
}
// the rules of a block (or of the sheet outside every block), as [selectors, declarations]
function rules(text) {
  return [...text.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => [m[1].split(",").map((s) => s.trim()), m[2]]);
}
const outside = () => CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g, "");

describe("signed in, the sentence is said where it can be seen", () => {
  test.each(["employee", "admin"])("%s: the rail's account block and the phone bar say the same sentence - its time a part of its own", async (mode) => {
    await signedIn(mode);
    const time = $("until").textContent.match(SENTENCE)[1];
    for (const el of [$("until"), $("untilBar")]) {
      expect(el.textContent).toBe(`Sign-in ends by ${time} at the latest`);
      expect(parts(el)).toEqual([["until-words", "Sign-in ends by "], ["until-time", time], ["until-words", " at the latest"]]);
    }
    expect(document.querySelector(".phone-bar").contains($("untilBar"))).toBe(true);
    expect($("rail").contains($("untilBar"))).toBe(false);
    expect(document.querySelector('[role="group"][aria-label="Your account"]').contains($("until"))).toBe(true);
  });

  test("a later word of the server moves both - each still one sentence", async () => {
    let moved = false;
    const later = session({ untilMin: 6 * 60 });
    const first = session();
    await signedIn("employee", { "GET /api/portal/auth/session": () => (moved ? later() : first()) });
    const before = $("until").textContent.match(SENTENCE)[1];
    moved = true;
    shown();                                            // the tab shown again asks the server at once (RS5)
    await wait(50);
    const after = $("until").textContent.match(SENTENCE)[1];
    expect(after).not.toBe(before);
    for (const el of [$("until"), $("untilBar")]) {
      expect(el.children.length).toBe(3);
      expect(el.querySelector(".until-time").textContent).toBe(after);
    }
  });
});

describe("signed out, neither says anything", () => {
  test("the start page: no sentence, no part of one", async () => {
    server = portalServer({});
    const page = loadPortal();
    page.App.boot();
    await wait(200);
    for (const el of [$("until"), $("untilBar")]) {
      expect(el.textContent).toBe("");
      expect(el.children.length).toBe(0);
    }
  });
});

describe("on a phone, one of the two is in reach at a time", () => {
  test("closed, the drawer (with the account block) is inert and the phone bar is not; open, the other way round", async () => {
    await signedIn("employee", { "GET /api/portal/history": { body: [] } }, { phone: true });
    const inert = (el) => !!el.closest("[inert]");
    expect([inert($("until")), inert($("untilBar"))]).toEqual([true, false]);
    $("menuBtn").click();
    expect([inert($("until")), inert($("untilBar"))]).toEqual([false, true]);
    $("drawerClose").click();
    expect([inert($("until")), inert($("untilBar"))]).toEqual([true, false]);
  });
});

describe("the style sheet", () => {
  test("folded, the address and the words around the time are clipped for the eye - the time is not", () => {
    const folded = rules(block("@media(min-width:761px){"));
    const clipped = folded.find(([, decls]) => /clip:rect\(0 0 0 0\)/.test(decls));
    expect(clipped[1]).toMatch(/position:absolute/);
    expect(clipped[0]).toEqual(expect.arrayContaining(['html[data-fold="1"] .account #who',
                                                       'html[data-fold="1"] .account .until-words']));
    expect(clipped[0].filter((s) => /\.who(?![\w-])|\.until(?![\w-])|\.until-time|#until(?![\w-])/.test(s))).toEqual([]);
  });

  test("no rule anywhere hides or clips the time", () => {
    const all = rules(CSS.replace(/\/\*[\s\S]*?\*\//g, "").replace(/@media[^{]*\{/g, ""));
    const time = /until-time|#until(?![\w-])|#untilBar|\.until(?![\w-])|\.until-bar(?![\w-])/;
    // (an empty line has no time in it: `.until-bar:empty` is not drawn - the next test)
    const hiding = all.filter(([sel, decls]) => sel.some((s) => time.test(s) && !/:empty$/.test(s))
      && /display:\s*none|visibility:\s*hidden|position:\s*absolute|clip:/.test(decls));
    expect(hiding).toEqual([]);
  });

  test("on a phone the bar's sentence is a line of its own, and an empty one is not drawn; wider the bar is not drawn", () => {
    const narrow = rules(block("@media(max-width:760px){"));
    const bar = narrow.find(([sel]) => sel.includes(".phone-bar"));
    expect(bar[1]).toMatch(/flex-wrap:wrap/);
    const line = narrow.find(([sel]) => sel.includes(".until-bar"));
    expect(line[1]).toMatch(/flex-basis:100%/);
    expect(rules(outside()).find(([sel]) => sel.includes(".until-bar:empty"))[1]).toMatch(/display:none/);
    expect(rules(outside()).find(([sel]) => sel.includes(".phone-bar"))[1]).toMatch(/display:none/);
  });
});
