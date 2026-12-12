// Phase 8, the portal plan's item 13: real buttons and links. "<- Back to my training" and "<- All employees" were
// <a> elements with no href: no Tab stop, no role a screen reader names, Enter did nothing - a keyboard could not go
// back - and their "<-" was read aloud. Now each is a button (the link's look kept - `linkish`), its arrow for the eye
// only. And every button the page's code builds says its type: a button with none is a form's submit button wherever
// it ends up inside a form.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { SOURCE, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const INDEX = readFileSync(join(process.cwd(), "..", "portal", "app", "static", "index.html"), "utf-8");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ANN = { id: "u1", full_name: "Ann Lee", email: "ann@example.test", job_title: "Clerk", department: "Finance",
              status: "active", band: "Low", hrs: 10, outstanding: 0, needs_inperson: false, campaigns_scored: 1,
              onboarded: true, two_step: true, assignments: [] };
const ASSIGNED = [{ id: "a1", status: "assigned", reason: "manual", best_score: 0,
                    module: { title: "USB safety", kind: "remediation", level: 1, description: "A lesson." } }];
const LESSON = { body: { module: { title: "USB safety", kind: "remediation", level: 1, min_seconds: 60,
                                   video_embed_url: null, resource_url: null, lesson_html: "<p>Read.</p>" },
                         questions: [], unlocked: true, watched_seconds: 60 } };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = undefined;
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
function heard(el) {
  const copy = el.cloneNode(true);
  for (const hidden of copy.querySelectorAll('[aria-hidden="true"]')) hidden.remove();
  return copy.textContent.replace(/\s+/g, " ").trim();
}
// Enter on a focused button: the browser's own activation - a click
function enter(el) {
  el.focus();
  const key = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
  el.dispatchEvent(key);
  if (!key.defaultPrevented && el.tagName === "BUTTON") el.click();
}

describe("the page's code (item 13)", () => {
  test("nothing but a button or a real link carries an action", () => {
    const carriers = [...(SOURCE + INDEX).matchAll(/<(\w+)\b[^>]*\sdata-act=[^>]*>/g)];
    expect(carriers.length).toBeGreaterThan(50);
    const others = carriers.filter(([tag, name]) => name !== "button" && !(name === "a" && /\shref=/.test(tag)));
    expect(others.map(([tag]) => tag.slice(0, 70))).toEqual([]);
  });

  test("every button the page builds says its type", () => {
    const untyped = [...(SOURCE + INDEX).matchAll(/<button\b(?![^>]*\stype=)[^>]*>/g)].map((m) => m[0].slice(0, 70));
    expect(untyped).toEqual([]);
  });
});

describe("the two ways back are buttons a keyboard reaches (item 13)", () => {
  test("a lesson's \"Back to my training\": a button, heard without its arrow; Enter goes back", async () => {
    server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages(),
                            "GET /api/portal/assignments": { body: ASSIGNED }, "GET /api/portal/assignments/a1": LESSON });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("employee");
    await wait(200);
    $("view").querySelector('[data-act="Emp.openModule"]').click();
    await wait(200);
    const back = $("view").querySelector('[data-act="Emp.back"]');
    expect([back.tagName, back.getAttribute("type"), back.classList.contains("linkish")]).toEqual(["BUTTON", "button", true]);
    expect(heard(back)).toBe("Back to my training");
    expect(text(back)).toBe("<- Back to my training");                   // the eye's arrow stays
    enter(back);
    await wait(200);
    expect($("view").querySelector("h1").textContent).toBe("My training");
  });

  test("an employee's page's \"All employees\": a button, heard without its arrow; Enter goes back", async () => {
    server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                            "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0,
                                                                        flagged: [], recent_tickets: [],
                                                                        pending_escalations: [] } },
                            "GET /api/portal/admin/employees": { body: [ANN] },
                            "GET /api/portal/admin/employees/u1": { body: ANN },
                            "GET /api/portal/admin/modules": { body: [] } });
    const page = loadPortal();
    page.App.boot();
    page.App.enter("admin");
    await wait(200);
    [...$("sideNav").querySelectorAll("button")].find((b) => text(b) === "Employees").click();
    await wait(200);
    [...$("view").querySelectorAll("button")].find((b) => text(b) === "View").click();
    await wait(200);
    const back = $("view").querySelector('[data-act="Adm.tab"][data-args=\'["employees"]\']');
    expect([back.tagName, back.getAttribute("type"), back.classList.contains("linkish")]).toEqual(["BUTTON", "button", true]);
    expect(heard(back)).toBe("All employees");
    enter(back);
    await wait(200);
    expect($("view").querySelector("h1").textContent).toBe("Employees");
  });
});
