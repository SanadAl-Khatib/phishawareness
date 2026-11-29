// Phase 8, item 6a (N706, N716): every screen of the page names itself in ONE h1 - its first heading - and the
// headings under it follow without a gap, so a screen reader's list of headings starts with where the person is.
// Each page of the employee's dashboard is headed by its own name (the rail's), not by one heading for all five -
// and each of the administrator's by its own name in the rail too (RP11);
// the administrator's Settings - three sections - get the h1 "Settings" above them. A dialog is not a screen: its
// heading stays an h2. A new screen puts the focus on its h1 (App.focusHeading), and a focused h1 shows the ring a
// focused h2 did.
import { CSS, SOURCE, employeePages, loadPortal, portalServer, session, signedOut, unloadPortal, wait } from
  "./harness.js";

const $ = (id) => document.getElementById(id);
const AT = "2026-10-28T08:15:00+00:00";
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const SETTINGS = { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                           onboarding_floor: 25, inperson_after_days: 14 } };
const COUNTRIES = { body: { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                            install_off: false, lookup: { provider: "IPinfo Lite", service: false } } };
const SECURITY = { body: { sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24",
                                        signed_in_at: AT, last_seen_at: AT }],
                           unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] } };
let server = null;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});

// the screen's headings in order, as [level, words] - the dialogs are not in the view
const outline = () => [...$("view").querySelectorAll("h1,h2,h3,h4,h5,h6")]
  .map((h) => [Number(h.tagName[1]), h.textContent.trim()]);
function headedBy(words) {
  const list = outline();
  expect(list[0]).toEqual([1, words]);                          // the first heading is the h1, naming the screen
  expect(list.filter(([level]) => level === 1)).toHaveLength(1);
  list.forEach(([level], i) => { if (i) expect(level).toBeLessThanOrEqual(list[i - 1][0] + 1); });   // no gap
  return list;
}
async function choose(name) {
  [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name).click();
  await wait(200);
}
// a style sheet's rules whose selector list holds `selector`
const rulesFor = (selector) => [...CSS.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .filter(([, selectors]) => selectors.split(",").map((s) => s.trim()).includes(selector))
  .map(([, , body]) => body);

test("the start page and both sign-in cards: one h1, the first heading, with the focus on it", async () => {
  server = portalServer({ "GET /api/portal/auth/session": signedOut() });
  const page = loadPortal();
  page.App.boot();
  await wait(200);
  headedBy("How would you like to continue?");
  expect(document.activeElement).toBe($("view").querySelector("h1"));
  page.App.enter("employee");
  await wait(200);
  headedBy("Sign in");
  expect(document.activeElement).toBe($("view").querySelector("h1"));
  page.Adm.authScreen();
  headedBy("Administrator sign in");
  expect(document.activeElement).toBe($("view").querySelector("h1"));
});

test("each page of the employee's dashboard is headed by its own name, the headings under it without a gap",
  async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/history": { body: [] },
                            "GET /api/portal/two-step": { body: { recovery_codes_left: 10 } },
                            "GET /api/portal/security": SECURITY });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    headedBy("My training");
    for (const name of ["Policies", "History", "Two-step sign-in", "Security", "My training"]) {
      await choose(name);
      headedBy(name);
      // the two pages that put the focus back on their own heading find it in the h1
      if (name === "Two-step sign-in") expect($("ts-title")).toBe($("view").querySelector("h1"));
      if (name === "Security") {
        expect($("sec-title")).toBe($("view").querySelector("h1"));
        expect(outline().filter(([level]) => level === 2).length).toBeGreaterThan(0);   // its sections, h2
      }
    }
  });

test("each of the administrator's pages is headed by its name - Settings' three sections under the h1 \"Settings\"",
  async () => {
    server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                            role: "org_admin", tenant_id: "t1" }),
                            "GET /api/portal/admin/overview": OVERVIEW,
                            "GET /api/portal/admin/employees": { body: [] },
                            "GET /api/portal/admin/policies": { body: [] },
                            "GET /api/portal/admin/modules": { body: [] },
                            "GET /api/portal/admin/ticket-config": { body: { enabled: false } },
                            "GET /api/portal/admin/tickets": { body: [] },
                            "GET /api/portal/admin/settings": SETTINGS,
                            "GET /api/portal/admin/sign-in-countries": COUNTRIES,
                            "GET /api/portal/admin/activity": { body: [] },
                            "GET /api/portal/admin/activity/review": { body: { entries: [] } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    headedBy("Overview");
    for (const [name, words] of [["Employees", "Employees"], ["Policies", "Policies"], ["Modules", "Modules"],
                                 ["Ticketing", "Ticketing"], ["Activity", "Activity"],
                                 ["Settings", "Settings"]]) {
      await choose(name);
      headedBy(words);
    }
    expect(outline().filter(([level]) => level === 2).map(([, words]) => words))
      .toEqual(["PhishAwareness connection", "Escalation policy", "Sign-in countries"]);
  });

test("a dialog is not a screen: each of the eight keeps its h2; the page's headings are two levels, none deeper", () => {
  for (const id of ["confirm-h", "still-h", "forget-h", "wasnt-h", "reset-h", "review-h", "allow-h", "remove-h"]) {
    expect(SOURCE.match(new RegExp(`<h2 id="${id}"`, "g"))).toHaveLength(1);
  }
  expect(SOURCE).not.toMatch(/<h[3-6][\s>]/);
});

test("a focused h1 shows the ring a focused h2 does", () => {
  expect(rulesFor("h1:focus").join(";")).toContain("outline:2px solid var(--accent)");
  expect(rulesFor("h2:focus").join(";")).toContain("outline:2px solid var(--accent)");
});
