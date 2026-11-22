// What the server sends is put on the page as TEXT, never as markup (6c review
// FX6 / S6): an employee's status, risk band and score, and an assignment's
// status went into innerHTML unescaped - the band is stored as PhishAwareness
// sent it (remediation.py `last_band`). The content security policy stops a
// script, not a made-up link or form. A value used as a class name is one the
// style sheet knows, or none.
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const LINK = '"><a id="planted" href="https://evil.example.test">Sign in again</a>';
const IMG = '<img id="planted-img" src="x">';
const HOSTILE = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance",
                  job_title: "Clerk", status: LINK, hrs: IMG, band: `Low ${IMG}`, campaigns_scored: 1,
                  outstanding: 0, needs_inperson: false, onboarded: true, two_step: true,
                  assignments: [{ module: "Phishing 101", reason: "manual", status: IMG, best_score: 0 }] };
let server;

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const planted = () => document.querySelector("#planted, #planted-img");
const button = (text, root = document) => [...root.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
const tap = async (text, root) => {
  button(text, root).click();
  await wait(200);
};
async function admin(rows, one = rows[0]) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(BOSS),
                          "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/employees": { body: rows },
                          [`GET /api/portal/admin/employees/${one.id}`]: { body: one },
                          "GET /api/portal/admin/modules": { body: [] } });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Employees");
}
const badges = (root) => [...root.querySelectorAll(".badge")].map((b) => [...b.classList]);

describe("the administrator's employee pages", () => {
  test("the list shows a status, band and score as text", async () => {
    await admin([HOSTILE]);
    expect(planted()).toBeNull();
    const row = document.querySelector("#admbody tbody tr");
    expect(row.children[1].textContent).toBe(LINK);
    expect(row.children[2].textContent).toBe(`Low ${IMG} ${IMG}`);
    // unknown values give no class
    expect(badges(row)).toEqual([["badge", "status"], ["badge"]]);
  });

  test("so do an employee's page and their training record", async () => {
    await admin([HOSTILE]);
    await tap("View", document.querySelector("#admbody tbody tr"));
    expect(planted()).toBeNull();
    const body = document.getElementById("admbody");
    expect(body.querySelector(".row.between .badge").textContent).toBe(LINK);
    expect(body.querySelector(".stat .n").textContent).toBe(`Low ${IMG} ${IMG}`);
    expect([...body.querySelectorAll("tbody tr td")].map((td) => td.textContent)[2]).toBe(IMG);
    expect(badges(body)).toEqual([["badge", "status"], ["badge"]]);
  });

  test("known values keep their classes - the colours", async () => {
    const ann = { ...HOSTILE, status: "remediation", band: "High", hrs: 61.5,
                  assignments: [{ module: "Phishing 101", reason: "manual", status: "completed", best_score: 1 }] };
    await admin([ann]);
    expect(badges(document.querySelector("#admbody tbody tr"))).toEqual([["badge", "status", "remediation"],
                                                                          ["badge", "High"]]);
    await tap("View", document.querySelector("#admbody tbody tr"));
    expect(badges(document.getElementById("admbody"))).toEqual([["badge", "status", "remediation"], ["badge", "High"]]);
    expect(document.querySelector("#admbody .stat .n").textContent).toBe("High 61.5");
  });

  test("the overview's flagged list: a known band only as its class", async () => {
    server = portalServer({ "GET /api/portal/admin/auth/session": session(BOSS),
                            "GET /api/portal/admin/overview": { body: { ...OVERVIEW.body, flagged: [
                              { full_name: "Ann", email: "ann@example.test", band: "Critical", elevated_since: null },
                              { full_name: "Bo", email: "bo@example.test", band: "Critical extra", elevated_since: null }] } } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    expect(badges(document.getElementById("admbody"))).toEqual([["badge", "Critical"], ["badge"]]);
  });
});

test("the employee's own dashboard shows their status, band and score as text", async () => {
  server = portalServer({ "GET /api/portal/auth/session": session(),
                          ...employeePages({ status: LINK, risk: { band: IMG, hrs: IMG } }) });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  expect(planted()).toBeNull();
  const stats = [...document.querySelectorAll("#view .stat .n")].map((n) => n.textContent);
  expect(stats.slice(0, 2)).toEqual([LINK, `${IMG} HRS ${IMG}`]);
  expect(badges(document.getElementById("view"))).toEqual([["badge", "status"], ["badge"]]);
});
