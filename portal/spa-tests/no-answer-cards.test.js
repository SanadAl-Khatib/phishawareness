// Phase 8, the re-review's Y4 (the third browser look's B3-3) and the manager's N1013: when the portal gives no answer
// at all - the network gone, the server down - `fetch` itself fails, and the browser's own words came through: the
// failure cards and their alert said "Failed to fetch" (Chrome, Edge), "NetworkError when attempting to fetch
// resource." (Firefox) or "Load failed" (Safari). Everywhere else the page says "The portal did not answer." - now
// every failure card does too: the administrator's pages, an employee's page and the overview, the employee's
// dashboard and History.
import process from "node:process";
import { NETWORK, buttonsIn, employeePages, loadPortal, portalServer, region, session, unloadPortal, wait } from
  "./harness.js";

const NO_ANSWER = "The portal did not answer.";
const ANN = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance", job_title: "Clerk",
              status: "active", hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false,
              onboarded: true, two_step: true, assignments: [] };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const READS = {
  "GET /api/portal/admin/employees": { body: [ANN] }, "GET /api/portal/admin/employees/e1": { body: ANN },
  "GET /api/portal/admin/policies": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/ticket-config": { body: { enabled: false } }, "GET /api/portal/admin/tickets": { body: [] },
  "GET /api/portal/admin/settings": { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1",
                                              pa_service_token_set: true, onboarding_floor: 25,
                                              inperson_after_days: 14 } },
  "GET /api/portal/admin/sign-in-countries": { body: { mode: "off", countries: [], time_zone: null,
                                                       second_source: false, read_at: null, install_off: false,
                                                       lookup: { provider: "IPinfo Lite", service: false } } },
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
  expect(unhandled).toEqual([]);
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
const h1 = () => document.querySelector("#view h1");
const inRail = (name) => [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name);
async function press(button) {
  button.focus();
  button.click();
  await wait(200);
}
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": OVERVIEW, ...READS, ...routes });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// the card says the page's own words, and so does its one alert - never the browser's
function saysNoAnswer(words) {
  expect(text(h1())).toBe(words);
  expect(text(h1().closest(".card"))).toContain(NO_ANSWER);
  expect(text($("view"))).not.toMatch(/fetch|NetworkError|Load failed/);
  expect(region("oops")).toBe(NO_ANSWER);
}

describe("no answer at all: every failure card says the page's own words (Y4)", () => {
  test.each([
    ["Employees", "GET /api/portal/admin/employees", "The employees could not be loaded"],
    ["Policies", "GET /api/portal/admin/policies", "The policies could not be loaded"],
    ["Modules", "GET /api/portal/admin/modules", "The training modules could not be loaded"],
    ["Ticketing", "GET /api/portal/admin/ticket-config", "The ticketing settings could not be loaded"],
    ["Settings", "GET /api/portal/admin/settings", "The settings could not be loaded"],
  ])("the administrator's %s", async (name, route, words) => {
    await admin({ [route]: NETWORK });
    await press(inRail(name));
    saysNoAnswer(words);
  });

  test("an employee's page", async () => {
    await admin({ "GET /api/portal/admin/employees/e1": NETWORK });
    await press(inRail("Employees"));
    await press([...document.querySelectorAll("#admbody tbody tr button")].find((b) => text(b) === "View"));
    saysNoAnswer("The employee's page could not be loaded");
  });

  test("the overview", async () => {
    await admin({ "GET /api/portal/admin/overview": NETWORK });
    saysNoAnswer("The overview could not be loaded");
  });

  test("the employee's dashboard", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/me": NETWORK });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    saysNoAnswer("Your training could not be loaded");
  });

  test("the employee's History, under its own h1", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/history": NETWORK });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    await press(inRail("History"));
    expect(text(h1())).toBe("History");
    expect(text($("empbody"))).toBe(`Could not load your training history: ${NO_ANSWER} Try again`);
    expect(region("oops")).toBe(`Could not load your training history: ${NO_ANSWER}`);
    expect(buttonsIn($("empbody")).map((b) => text(b))).toEqual(["Try again"]);
  });
});
