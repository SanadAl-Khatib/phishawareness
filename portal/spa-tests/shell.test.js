// Phase 8, item 5a: the page's shell - a rail at the side with the product's mark and name, the pages'
// navigation (its buttons came with Phase 8, item 5b) and the account block at its foot; the main part holding the page and
// its messages; a skip link first (N709); the theme switch (N707). The ids the page and its tests use are kept.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { employeePages, loadPortal, portalServer, session, system, unloadPortal, wait } from "./harness.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const INDEX = readFileSync(join(STATIC, "index.html"), "utf-8");
const MARK = ['<path d="M12 3 21.5 20h-19Z"', '<circle cx="12.8" cy="9.3" r="0.9"',
              '<path d="M12.8 10.2v5a2.4 2.4 0 0 1-4.8 0v-1.3l1.2 1"'];
const $ = (id) => document.getElementById(id);
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function start(options = {}, routes = {}) {
  server = portalServer(routes);
  const page = loadPortal(options);
  page.App.boot();
  await wait(200);
  return page;
}
async function signedIn(mode) {
  const page = await start({}, mode === "employee"
    ? { "GET /api/portal/auth/session": session(), ...employeePages() }
    : { "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test", role: "org_admin",
                                                       tenant_id: "t1" }),
        "GET /api/portal/admin/overview": OVERVIEW });
  page.App.enter(mode);
  await wait(200);
  return page;
}

describe("the landmarks", () => {
  test("one header - the rail - and one main holding the page, its messages and the toast", async () => {
    await start();
    expect(document.querySelectorAll("header")).toHaveLength(1);
    expect(document.querySelectorAll("main")).toHaveLength(1);
    for (const id of ["view", "say", "oops", "outside", "left-in", "toast"]) {
      expect(document.querySelector("main").contains($(id)), id).toBe(true);
    }
    const nav = $("sideNav");
    expect([nav.tagName, nav.getAttribute("aria-label")]).toEqual(["NAV", "Pages"]);
    expect(document.querySelector("header").contains(nav)).toBe(true);
  });

  test("everything shown is inside the header or the main - but the skip link", async () => {
    await start();
    // a closed dialog is not drawn - the cover (G1) is index.html's own, shown only while the page is away
    const outside = [...document.body.children].filter((el) => el.tagName !== "SCRIPT" && el.id !== "skipLink"
      && !el.querySelector("header") && !el.querySelector("main") && !(el.tagName === "DIALOG" && !el.open));
    expect(outside.map((el) => el.outerHTML.slice(0, 60))).toEqual([]);
  });
});

describe("the skip link (N709)", () => {
  test("is the first thing Tab reaches and moves the focus to the main part, the address untouched", async () => {
    await start();
    const reachable = [...document.querySelectorAll("a[href], button, input, select, textarea, [tabindex]")]
      .filter((el) => el.getAttribute("tabindex") !== "-1");
    expect(reachable[0]).toBe($("skipLink"));
    expect($("skipLink").textContent).toBe("Skip to content");
    const address = location.href;
    const click = new MouseEvent("click", { bubbles: true, cancelable: true });
    $("skipLink").dispatchEvent(click);
    expect(click.defaultPrevented).toBe(true);           // the link's own jump - into the address - cancelled
    expect(document.activeElement).toBe($("main"));
    expect(location.href).toBe(address);
  });
});

describe("the account block (N709)", () => {
  test("is a group named \"Your account\" - signed in, it names the account, its end and its kind", async () => {
    await signedIn("employee");
    const group = document.querySelector('[role="group"][aria-label="Your account"]');
    for (const id of ["who", "until", "themeBtn", "logoutBtn"]) expect(group.contains($(id)), id).toBe(true);
    expect(document.querySelector("header").contains(group)).toBe(true);
    expect($("who").textContent).toBe("ann@example.test");
    expect($("until").textContent).toMatch(/^Sign-in ends by \d\d:\d\d at the latest$/);
    expect($("modeLabel").textContent).toBe("Employee");
    expect($("logoutBtn").classList.contains("hidden")).toBe(false);
  });

  test("an administrator's kind is named too", async () => {
    await signedIn("admin");
    expect([$("who").textContent, $("modeLabel").textContent]).toEqual(["boss@acme.test", "Administrator"]);
  });

  test("at the start page it names no one, offers no Sign out and no kind", async () => {
    await start();
    expect([$("who").textContent, $("until").textContent, $("modeLabel").textContent]).toEqual(["", "", ""]);
    expect($("logoutBtn").classList.contains("hidden")).toBe(true);
  });
});

describe("the theme switch (N707)", () => {
  test("is a switch whose words are always \"Dark mode\" - on while the page is dark; it keeps the choice", async () => {
    await start({ prefersLight: false });
    const sw = $("themeBtn");
    expect([sw.tagName, sw.type, sw.getAttribute("role"), sw.getAttribute("aria-checked"), sw.textContent.trim()])
      .toEqual(["BUTTON", "button", "switch", "true", "Dark mode"]);
    sw.click();
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect([sw.getAttribute("aria-checked"), sw.textContent.trim()]).toEqual(["false", "Dark mode"]);
    expect(localStorage.getItem("portal_theme")).toBe("light");
    sw.click();
    expect([document.documentElement.getAttribute("data-theme"), sw.getAttribute("aria-checked")])
      .toEqual(["dark", "true"]);
  });

  test("says what is shown while it follows the system", async () => {
    await start({ prefersLight: true });
    expect($("themeBtn").getAttribute("aria-checked")).toBe("false");
    system.change(false);
    expect($("themeBtn").getAttribute("aria-checked")).toBe("true");
  });
});

describe("the mark (N702)", () => {
  test("is the product's drawing, inline, in its place's colour, unseen by screen readers", async () => {
    await start();
    const svg = document.querySelector("header .mark svg");
    expect([svg.getAttribute("aria-hidden"), svg.getAttribute("focusable"), svg.getAttribute("stroke")])
      .toEqual(["true", "false", "currentColor"]);
    for (const part of MARK) expect(svg.outerHTML).toContain(part);
    expect(document.querySelector("header").textContent).toContain("Awareness & Remediation Portal");
  });

  test("the tab's icon is the same drawing, a file of the page", () => {
    expect(INDEX).toContain('<link rel="icon" href="/favicon.svg" type="image/svg+xml">');
    const icon = readFileSync(join(STATIC, "favicon.svg"), "utf-8");
    for (const part of MARK) expect(icon).toContain(part);
    expect(icon).toMatch(/^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg" viewBox="0 0 24 24">/);
  });
});
