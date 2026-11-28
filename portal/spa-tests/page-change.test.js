// Phase 8, item 6b (N706): after a page change the focus goes to the new page's h1 - its name, which a screen reader
// reads on arrival - on a wide screen as on a phone (item 8 did the phone's); the rail marks the page shown
// (aria-current). Each page of the employee's dashboard has a title of its own (Policies and History were titled
// "My training"). A focused heading's ring hugs its words: an h1, and an h2 the page focuses, are as wide as their
// words - not as wide as their card - and the start page's centred h1 stays centred.
import { CSS, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
const AT = "2026-10-28T08:15:00+00:00";
const SECURITY = { body: { sessions: [{ id: "s1", this_one: true, browser: "Firefox", network: "203.0.113.0/24",
                                        signed_in_at: AT, last_seen_at: AT }],
                           unfinished: [], devices: [], sign_ins: [], events: [], wrong_passwords: [] } };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const SUFFIX = " - Awareness & Remediation Portal";
let server = null;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});

async function choose(name) {
  const pressed = [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name);
  pressed.focus();
  pressed.click();
  await wait(200);
}
async function employee() {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": { body: [] },
                          "GET /api/portal/two-step": { body: { recovery_codes_left: 10 } },
                          "GET /api/portal/security": SECURITY });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}
// a style sheet's rules whose selector list holds `selector`
const rulesFor = (selector) => [...CSS.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .filter(([, selectors]) => selectors.split(",").map((s) => s.trim()).includes(selector))
  .map(([, , body]) => body);

test("an employee's page chosen in the rail: the focus is on the new page's h1, the page marked in the rail",
  async () => {
    await employee();
    for (const name of ["History", "Security", "Policies", "Two-step sign-in", "My training"]) {
      await choose(name);
      const h1 = $("view").querySelector("h1");
      expect(h1.textContent.trim()).toBe(name);
      expect(document.activeElement).toBe(h1);
      expect($("sideNav").querySelector('[aria-current="page"]').textContent.trim()).toBe(name);
    }
  });

test("an administrator's page chosen in the rail: the focus is on the new page's h1", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/employees": { body: [] },
                          "GET /api/portal/admin/modules": { body: [] } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  for (const [name, words] of [["Employees", "Employees"], ["Modules", "Training modules"], ["Overview", "Overview"]]) {
    await choose(name);
    expect(document.activeElement).toBe($("view").querySelector("h1"));
    expect(document.activeElement.textContent.trim()).toBe(words);
  }
});

test("each page of the employee's dashboard has a title of its own, naming it", async () => {
  await employee();
  const titles = [document.title];
  for (const name of ["Policies", "History", "Two-step sign-in", "Security"]) {
    await choose(name);
    titles.push(document.title);
  }
  expect(titles).toEqual(["My training", "Policies", "History", "Two-step sign-in", "Security"]
    .map((name) => name + SUFFIX));
});

test("a focused heading's ring hugs its words: an h1 and a focusable h2 as wide as their words, a centred h1 centred",
  () => {
    for (const selector of ["h1", "h2[tabindex]"]) {
      const body = rulesFor(selector).join(";");
      expect(body).toContain("width:fit-content");
      expect(body).toContain("max-width:100%");
    }
    const centred = rulesFor("h1.center").join(";");
    expect(centred).toContain("margin-left:auto");
    expect(centred).toContain("margin-right:auto");
  });
