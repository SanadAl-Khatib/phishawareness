// Phase 8, RP4 (the portal page's accessibility review, MEDIUM; older than Phase 8), its first half: a page whose read
// fails was left on "Loading..." - no heading, no way on, the focus on the page body - and a passing 2.6 s toast was
// all it said. Now each says so in a card of its own, as the overview and Activity already did: an h1 naming what
// could not be loaded, the reason, "Try again" (that page read again), the focus on the h1 and the reason said as an
// alert. The employee's History keeps its page's own h1 ("History") and says it under it, as the Security page does.
import process from "node:process";
import { buttonsIn, employeePages, loadPortal, portalServer, region, session, signedOut, unloadPortal, wait } from
  "./harness.js";

const BUSY_WORDS = "The server is busy - try again in a moment.";
const BUSY = { status: 503, body: { detail: BUSY_WORDS } };
const ANN = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance", job_title: "Clerk",
              status: "active", hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false,
              onboarded: true, two_step: true, assignments: [] };
const SETTINGS = { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                           onboarding_floor: 25, inperson_after_days: 14 } };
const COUNTRIES = { body: { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                            install_off: false, lookup: { provider: "IPinfo Lite", service: false } } };
const READS = {
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/e1": { body: ANN },
  "GET /api/portal/admin/policies": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: false } }, "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": SETTINGS, "GET /api/portal/admin/sign-in-countries": COUNTRIES,
};
let server, unhandled;

const onUnhandled = (reason) => { unhandled.push(String(reason)); };
beforeEach(() => {
  vi.useFakeTimers();
  unhandled = [];
  process.on("unhandledRejection", onUnhandled);
});
afterEach(() => {
  process.off("unhandledRejection", onUnhandled);
  expect(unhandled).toEqual([]);                                     // no TypeError behind the page's back
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => document.querySelector("#view h1");
async function admin(failing) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          ...READS, [failing]: [BUSY, READS[failing]] });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function press(button) {
  button.focus();
  button.click();
  await wait(200);
}
const inRail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name);
// the card a failed read draws, then "Try again" reads that page again and draws it
async function failsThenTries(words, drawn) {
  expect(text(h1())).toBe(words);
  expect(document.activeElement).toBe(h1());
  expect(text($("view"))).not.toContain("Loading...");
  expect(text(h1().closest(".card"))).toContain(BUSY_WORDS);
  expect(region("oops")).toBe(BUSY_WORDS);
  expect(region("toast")).toBe("");
  await press(buttonsIn(h1().closest(".card")).find((b) => b.textContent.trim() === "Try again"));
  expect(text(h1())).toBe(drawn);
  expect(document.activeElement).toBe(h1());                          // the button went: the focus on the page drawn
}

test.each([
  ["Employees", "GET /api/portal/admin/employees", "The employees could not be loaded", "Employees"],
  ["Policies", "GET /api/portal/admin/policies", "The policies could not be loaded", "Policies"],
  ["Modules", "GET /api/portal/admin/modules", "The training modules could not be loaded", "Training modules"],
  ["Ticketing", "GET /api/portal/admin/ticket-config", "The ticketing settings could not be loaded",
   "Ticketing integration"],
  ["Settings", "GET /api/portal/admin/settings", "The settings could not be loaded", "Settings"],
])("%s: a read that fails is said in its own card - its h1 focused, the reason, Try again", async (name, route, words,
  drawn) => {
  await admin(route);
  await press(inRail(name));
  await failsThenTries(words, drawn);
});

test("an employee's page: the same, and Try again reads that employee again", async () => {
  await admin("GET /api/portal/admin/employees/e1");
  await press(inRail("Employees"));
  await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => b.textContent.trim() === "View"));
  await failsThenTries("The employee's page could not be loaded", "Ann Lee");
  expect(server.sent("GET /api/portal/admin/employees/e1")).toHaveLength(2);
});

test("the employee's History: said under the page's own h1, the focus on it, Try again", async () => {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": [BUSY, { body: [] }] });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await press(inRail("History"));
  expect(text(h1())).toBe("History");
  expect(document.activeElement).toBe(h1());
  expect(text($("empbody"))).toBe(`Could not load your training history: ${BUSY_WORDS} Try again`);
  expect(region("oops")).toBe(`Could not load your training history: ${BUSY_WORDS}`);
  expect(region("toast")).toBe("");
  await press(buttonsIn($("empbody")).find((b) => b.textContent.trim() === "Try again"));
  expect(text($("empbody"))).toBe("No attempts yet.");
  expect(document.activeElement).toBe(h1());
});

test("a read that ends the sign-in is the signed-out screen's to say - no failure card, no word of it", async () => {
  await admin("GET /api/portal/admin/employees");
  server.on("GET /api/portal/admin/employees", signedOut("idle", "Ended for idling."));
  server.on("POST /api/portal/admin/auth/logout", { status: 204 });
  await press(inRail("Employees"));
  expect(text(h1())).toBe("You are signed out");
  expect(region("oops")).toBe("Ended for idling.");
  unloadPortal();
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                          "GET /api/portal/history": signedOut("idle", "Ended for idling."),
                          "POST /api/portal/auth/logout": { status: 204 } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  await press(inRail("History"));
  expect(text(h1())).toBe("You are signed out");
  expect(region("oops")).toBe("Ended for idling.");
});
