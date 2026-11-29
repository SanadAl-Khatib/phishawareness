// Phase 8, the portal's accessibility review RP11: words. A symbol beside a button's or a link's words - "↻ Run sync
// & escalation now", "↗ Open the official resource", "Lesson complete ✓" - was read aloud as a word of its own
// ("clockwise open circle arrow ..."): each is drawn for the eye only now, and the words alone say what it does. The
// account block is the group "Your account" only while there is an account - at the start page it holds the "Dark
// mode" switch alone, and a screen reader heard an account group with no account in it. And each of the
// administrator's pages is headed by its own name in the rail - "Modules", "Ticketing" - as the employee's are (N716).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { SOURCE, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const INDEX = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "index.html"), "utf-8");
// arrows, the dingbats (ticks and crosses among them) and the supplemental arrows
const SYMBOL = /[←-⇿✀-➿⟰-⟿⤀-⥿⬀-⯿]/gu;
const $ = (id) => document.getElementById(id);
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);     // the code's own test asks nothing
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
// what a screen reader hears of an element: its words, without what is hidden from it
function heard(el) {
  const copy = el.cloneNode(true);
  for (const hidden of copy.querySelectorAll('[aria-hidden="true"]')) hidden.remove();
  return copy.textContent.replace(/\s+/g, " ").trim();
}
const unheard = (el) => [...el.querySelectorAll('[aria-hidden="true"]')].map((s) => s.textContent);
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                          "GET /api/portal/admin/overview": OVERVIEW, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
const LESSON = "GET /api/portal/assignments/a1";
async function lessonDone() {
  const module = { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." };
  server = portalServer({
    "GET /api/portal/auth/session": session(), ...employeePages(),
    "GET /api/portal/assignments": { body: [{ id: "a1", status: "assigned", reason: "manual", best_score: 0, module }] },
    [LESSON]: { body: { module: { ...module, min_seconds: 60, video_embed_url: null, lesson_html: "<p>Read.</p>",
                                  resource_url: "https://example.org/usb" },
                        questions: [], unlocked: true, watched_seconds: 60 } } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  $("view").querySelector('[data-act="Emp.openModule"]').click();
  await wait(200);
}

describe("a symbol is for the eye: the words alone say what it does (RP11)", () => {
  test("every symbol in the page's code is inside an element hidden from a screen reader", () => {
    expect(SOURCE.match(SYMBOL).length).toBeGreaterThan(0);      // the test reads the page's code
    for (const [name, text] of [["the scripts", SOURCE], ["index.html", INDEX]]) {
      const all = (text.match(SYMBOL) || []).length;
      const hidden = [...text.matchAll(/<span aria-hidden="true">([^<]*)<\/span>/g)]
        .reduce((n, m) => n + (m[1].match(SYMBOL) || []).length, 0);
      expect(hidden, name).toBe(all);
    }
  });

  test("Run sync is heard as its words - its arrow is drawn, not said", async () => {
    await admin();
    const sync = $("view").querySelector('[data-act="Adm.sync"]');
    expect(heard(sync)).toBe("Run sync & escalation now");
    expect(unheard(sync)).toEqual(["↻"]);
  });

  test("a lesson's resource link and its finished line are heard as their words", async () => {
    await lessonDone();
    const link = $("view").querySelector('a[href="https://example.org/usb"]');
    expect(heard(link)).toBe("Open the official resource (opens in a new tab)");
    expect(unheard(link)).toEqual(["↗"]);
    expect(heard($("dwelltxt"))).toBe("Lesson complete");
    expect(unheard($("dwelltxt"))).toEqual(["✓"]);
    expect($("dwelltxt").textContent.replace(/\s+/g, " ").trim()).toBe("Lesson complete ✓");    // the eye's line
  });
});

describe("the account block is the group \"Your account\" only while there is an account (RP11)", () => {
  const block = () => document.querySelector(".account");
  const named = () => [block().getAttribute("role"), block().getAttribute("aria-label")];

  test("at the start page it names no group - it holds the theme switch alone", async () => {
    server = portalServer({});
    const page = loadPortal();
    page.App.boot();
    await wait(200);
    expect(block().contains($("themeBtn"))).toBe(true);
    expect(named()).toEqual([null, null]);
    expect(document.querySelector('[aria-label="Your account"]')).toBeNull();
  });

  test("signed in it is the group \"Your account\"; signed out, at the start page again, it is not", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "POST /api/portal/auth/logout": { body: { status: "signed_out" } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    expect(named()).toEqual(["group", "Your account"]);
    for (const id of ["who", "until", "themeBtn", "logoutBtn"]) expect(block().contains($(id)), id).toBe(true);
    $("logoutBtn").click();
    await wait(200);
    expect($("view").querySelector("h1").textContent).toBe("How would you like to continue?");
    expect(named()).toEqual([null, null]);
  });

  test("an administrator's account is named the same way", async () => {
    await admin();
    expect(named()).toEqual(["group", "Your account"]);
  });
});

test("each of the administrator's pages is headed by its own name in the rail, as the employee's are (N716)",
  async () => {
    await admin({ "GET /api/portal/admin/employees": { body: [] },
                  "GET /api/portal/admin/policies": { body: [] },
                  "GET /api/portal/admin/modules": { body: [] },
                  "GET /api/portal/admin/ticket-config": { body: { enabled: false } },
                  "GET /api/portal/admin/tickets": { body: [] },
                  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1",
                                                              pa_service_token_set: true, onboarding_floor: 25,
                                                              inperson_after_days: 14 } },
                  "GET /api/portal/admin/sign-in-countries": { body: {
                    mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                    install_off: false, lookup: { provider: "IPinfo Lite", service: false } } },
                  "GET /api/portal/admin/activity": { body: [] },
                  "GET /api/portal/admin/activity/review": { body: { entries: [] } } });
    const names = [...$("sideNav").querySelectorAll("button")].map((b) => b.textContent.trim());
    expect(names).toEqual(["Overview", "Employees", "Policies", "Modules", "Ticketing", "Settings", "Activity"]);
    for (const name of names) {
      [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name).click();
      await wait(200);
      expect($("view").querySelector("h1").textContent.trim(), name).toBe(name);
    }
  });
