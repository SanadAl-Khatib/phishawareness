// Phase 8, Gate 2's G1 (the user's choice of 6 Dec 2026), part 1 - the cover: a page the browser gives back from its
// back-forward cache shows nothing of the account on the browser's word alone (the manager's plan_p8_g1.md, R1-R9 with
// its section 7 - N2300-N2305, N2308 - and the security review of that plan). At EVERY pagehide while an account's pages
// are shown, the handler itself puts data-away on <html>, and the page's own sheet hides everything but the cover and
// the code to go on; at a pageshow with `persisted` the cover is set again, the return numbered, the sign-in asked at
// once; only the server's 200 to a question asked since the cover was last set takes it away. jsdom draws nothing:
// what a browser paints before pageshow, and its back-forward cache itself, are the browser look's (chat58_d.md).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { CSS, SOURCE, deferred, employeePages, loadPortal, portalServer, pressEscape, session, signedOut,
         unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const PAUSED = { status: 401, body: { detail: "This sign-in is being used from a network it has not used before. "
  + "Type the code from your authenticator app to go on.", code: "confirm_again" } };
const ASKING = "This page is hidden until the server confirms that you are still signed in.";
const $ = (id) => document.getElementById(id);
const covered = () => document.documentElement.hasAttribute("data-away");
const asked = (key = SESSION) => server.sent(key).length;
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

async function employee(routes = {}) {
  server = portalServer({ [SESSION]: session(), ...employeePages(), ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  return page;
}
async function admin() {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  return page;
}
const left = (persisted = true) => window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted }));
const restored = (persisted = true) => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted }));
function shown() {
  const had = Object.getOwnPropertyDescriptor(document, "visibilityState");
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
  document.dispatchEvent(new Event("visibilitychange"));
  if (had) Object.defineProperty(document, "visibilityState", had);
  else delete document.visibilityState;
}
// The session question's answers, held: each question waits until the test answers it (the server's 200 by default)
function held(key = SESSION) {
  const waiting = [], ok = session();
  server.on(key, () => { const d = deferred(); waiting.push(d); return d.promise; });
  return { get count() { return waiting.length; },
           answer(a = ok()) { waiting.shift().resolve(a); return wait(10); } };
}
// every change of an element's text (a live region's words said)
function changes(el) {
  const seen = [];
  new MutationObserver((list) => seen.push(...list)).observe(el, { childList: true, characterData: true, subtree: true });
  return seen;
}
const pageButton = () => document.querySelector("#sideNav button:not([aria-current])");

describe("R1 - covered at every pagehide, in the handler itself", () => {
  // N2416 (the eighth look's B8-LN-1): the cover takes the focus as it is set - in the pagehide handler too, after the
  // place of the focus is read: at a return a screen reader met the hidden page's focused control before the cover
  test("an employee's pages: set before the handler returns - the cover raised, its heading focused, nothing said "
    + "(N2416)", async () => {
    await employee();
    const at = pageButton();
    at.focus();
    const said = changes($("away-p"));
    const before = asked();
    left();
    expect(covered()).toBe(true);                  // no await, no timer, no request between the event and the cover
    expect($("away").open).toBe(true);             // raised in the handler itself
    expect(document.activeElement).toBe($("away-h"));
    await wait(400);                               // less than the half second of a pagehide that led nowhere
    expect(said).toEqual([]);
    expect($("away-p").textContent).toBe(ASKING);  // as index.html has it
    expect(asked()).toBe(before);
  });

  test("an administrator's pages too - and a pagehide whose page is not kept (`persisted` false)", async () => {
    await admin();
    left(false);
    expect(covered()).toBe(true);
  });

  test("a tab with no account on it is not covered: the start page, a sign-in form", async () => {
    server = portalServer({ [SESSION]: signedOut() });
    const page = loadPortal();
    page.App.boot();
    await wait(200);
    left();
    expect(covered()).toBe(false);
    page.App.enter("employee");
    await wait(200);
    expect(document.querySelector("#view form")).not.toBeNull();
    left();
    expect(covered()).toBe(false);
  });

  test("the sheet hides every element but the cover and the code to go on - over the open drawer's own rule", () => {
    server = portalServer({});
    const plain = CSS.replace(/\/\*[\s\S]*?\*\//g, "");
    expect(plain).toContain("html[data-away] body *{visibility:hidden !important}");
    const shownBy = [...plain.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
      .filter((m) => /visibility:visible !important/.test(m[2])).map((m) => m[1].trim());
    expect(shownBy).toEqual(["html[data-away] #away,html[data-away] #away *,html[data-away] #confirm-dlg,"
      + "html[data-away] #confirm-dlg *"]);
    // the phone's open drawer shows itself - without !important: the cover's rule wins (the review's change 1)
    expect(plain).toMatch(/\.shell\.drawer-open \.rail\{[^}]*visibility:visible[;}]/);
    expect(plain.match(/visibility:visible !important/g)).toHaveLength(1);
    // drawn while the page is away, also before the return opens it
    expect(plain).toMatch(/html\[data-away\] #away\{display:flex\}/);
  });

  test("only the cover's code writes data-away - set in one place, taken away in one", () => {
    server = portalServer({});
    const code = SOURCE.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
    expect(code.match(/setAttribute\('data-away'/g)).toHaveLength(1);
    expect(code.match(/removeAttribute\('data-away'/g)).toHaveLength(1);
    expect(code.match(/data-away/g)).toHaveLength(2);
    const theme = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "js", "theme.js"), "utf-8");
    expect(theme).not.toContain("data-away");
  });
});

describe("R2, R3 - back from the cache: covered again, asked at once, shown again only by the server's yes", () => {
  test("the question goes at once; the cover takes the focus and says it is checking; the 200 gives the page back", async () => {
    await employee();
    const q = held();
    const at = pageButton();
    at.focus();
    left();
    restored();
    expect(q.count).toBe(1);                       // asked in the handler itself
    await wait(150);
    expect(covered()).toBe(true);
    expect($("away").open).toBe(true);
    expect(document.activeElement).toBe($("away-h"));
    expect($("away-p").textContent).toBe(ASKING);
    expect($("awayAgain").classList.contains("hidden")).toBe(true);
    await q.answer();
    expect(covered()).toBe(false);
    expect($("away").open).toBe(false);
    expect(document.activeElement).toBe(at);        // where it was when the page was left
    expect(q.count).toBe(0);
    await wait(2000);
    expect(q.count).toBe(0);                       // the page that left was frozen: its half second asks nothing
  });

  test("a page whose pagehide did not run is covered at pageshow", async () => {
    await employee();
    const q = held();
    restored();
    expect(covered()).toBe(true);
    expect(q.count).toBe(1);
    await q.answer();
    expect(covered()).toBe(false);
  });

  test("a first pageshow, and a tab shown again, cover nothing - they ask as before", async () => {
    await employee();
    const before = asked();
    restored(false);
    shown();
    await wait(200);
    expect(covered()).toBe(false);
    expect(asked()).toBe(before + 1);
  });

  test("an answer to a question sent before the page was left never uncovers - also when it is the latest one", async () => {
    await employee();
    const q = held();
    shown();                                       // asked - its answer held
    expect(q.count).toBe(1);
    left();                                        // the page goes on running: the pagehide led nowhere
    await q.answer();                              // the server's 200, to the question sent BEFORE the leave
    expect(covered()).toBe(true);
    await wait(500);                               // the page that did not leave asks again (N2308)
    expect(q.count).toBe(1);
    await q.answer();
    expect(covered()).toBe(false);
  });

  test("... and one sent after the leave but before the return - the page's own minute, while the code question waits",
    async () => {
      const pages = employeePages();
      await employee({ "GET /api/portal/me": [PAUSED, pages["GET /api/portal/me"]],
                       "POST /api/portal/auth/session/confirm": { body: { status: "confirmed" } } });
      expect($("confirm-dlg").open).toBe(true);
      const q = held();
      left();
      await wait(60_000);                          // the watch's own question (askNow sends none while the code waits)
      expect(q.count).toBe(1);
      restored();
      await wait(10);
      expect(q.count).toBe(1);                     // nothing more asked while the code question waits
      expect(document.activeElement).toBe($("cc"));
      await q.answer();                            // the 200 of the question sent before the return
      expect(covered()).toBe(true);
      $("cc").value = "123456";
      $("cc").form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
      await wait(10);
      expect($("confirm-dlg").open).toBe(false);
      expect(q.count).toBe(1);                     // the question over: the sign-in asked at once (R5)
      await q.answer();
      expect(covered()).toBe(false);
    });
});

describe("N2308 - a pagehide that led nowhere does not lock the page", () => {
  test("half a second later the page that did not leave asks - only asks - and the 200 uncovers it", async () => {
    await employee();
    const at = pageButton();
    at.focus();
    const before = asked();
    left();
    expect(document.activeElement).toBe($("away-h"));   // on the cover all along - nothing hidden holds it (N2416)
    await wait(400);
    expect(asked()).toBe(before);
    expect(document.activeElement).toBe($("away-h"));
    await wait(200);
    expect(asked()).toBe(before + 1);
    expect(covered()).toBe(false);
    expect($("away").open).toBe(false);
    expect(document.activeElement).toBe(at);       // the place it had, given back (N2410)
  });

  test("... the code question open above the page, the focus in it: it keeps the focus at the pagehide (N2416)",
    async () => {
      const pages = employeePages();
      await employee({ "GET /api/portal/me": [PAUSED, pages["GET /api/portal/me"]] });
      expect($("confirm-dlg").open).toBe(true);
      $("cc").focus();
      $("cc").value = "12";
      left();
      expect($("away").open).toBe(true);
      expect($("confirm-dlg").open).toBe(true);    // above the cover
      expect(document.activeElement).toBe($("cc"));
      expect($("cc").value).toBe("12");
    });

  test("... and asks when the tab is shown again meanwhile: the 200 uncovers it", async () => {
    await employee();
    const before = asked();
    left();
    shown();
    expect(asked()).toBe(before + 1);
    await wait(10);
    expect(covered()).toBe(false);
  });
});

describe("R7 - the cover is a screen of its own", () => {
  test("the product's mark and name, one heading, one sentence heard, one button", () => {
    server = portalServer({});
    const page = loadPortal();
    const c = $("away");
    expect(c.tagName).toBe("DIALOG");
    expect(c.getAttribute("aria-labelledby")).toBe("away-name");   // the product's line: the heading is heard once (N2417)
    expect(c.querySelector(".card-brand .name").textContent).toBe(page.App.PRODUCT);
    expect(c.querySelector(".card-brand .mark svg").getAttribute("aria-hidden")).toBe("true");
    expect([...c.querySelectorAll("h1,h2,h3,h4")].map((h) => [h.tagName, h.textContent])).toEqual([["H2",
      "Checking your sign-in"]]);
    expect($("away-p").getAttribute("aria-live")).toBe("polite");
    expect($("away-p").getAttribute("role")).toBeNull();        // no status line the page's say() writes into
    expect([...c.querySelectorAll("button")].map((b) => [b.textContent.trim(), b.type])).toEqual([["Try again",
      "button"]]);
    expect(c.querySelectorAll("p")).toHaveLength(1);
  });

  test("Escape does nothing on it; closed from outside while covered, it is back at once", async () => {
    await employee();
    held();
    left();
    restored();
    await wait(10);
    pressEscape();
    expect($("away").open).toBe(true);
    const cancel = new Event("cancel", { cancelable: true });
    $("away").dispatchEvent(cancel);
    expect(cancel.defaultPrevented).toBe(true);
    $("away").close();
    expect($("away").open).toBe(true);
    expect(document.activeElement).toBe($("away-h"));
  });
});
