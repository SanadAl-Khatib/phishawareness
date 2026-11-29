// Phase 8, RP2 (the portal page's accessibility review, HIGH; older than Phase 8): every field of the page has a
// label tied to it, so a screen reader names it by its visible words and voice control reaches it by them (WCAG
// 1.3.1, 4.1.2, 3.3.2, 2.5.3). 29 fields of the administrator's Policies, Modules, Ticketing and Settings pages had a
// <label> with no `for` that did not wrap them - named by their placeholder or by nothing - and the employee page's
// "Assign a module" list had no label at all. The first test reads EVERY field the page's scripts and index.html can
// write, so a new field without a tie fails here; the second renders those pages and asks each field its name.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { SCRIPTS, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const STATIC = join(process.cwd(), "..", "portal", "app", "static");
const FIELD = /<(input|select|textarea)\b[^>]*>/g;
// The fields of one file's text that no label names: none of aria-label / aria-labelledby, no label `for` its id,
// and no <label> open around it.
function untied(text) {
  const out = [];
  for (const m of text.matchAll(FIELD)) {
    const tag = m[0], at = m.index;
    if (/\saria-label(ledby)?="/.test(tag)) continue;
    const id = (tag.match(/\sid="([^"]+)"/) || [])[1];
    if (id && text.includes(`for="${id}"`)) continue;
    if (text.lastIndexOf("<label", at) > text.lastIndexOf("</label>", at)) continue;          // wrapped by its label
    out.push(`line ${text.slice(0, at).split("\n").length}: ${tag.replace(/\s+/g, " ").slice(0, 70)}`);
  }
  return out;
}

test("every field any script of the page can write - and index.html - has a label tied to it", () => {
  const files = [...SCRIPTS, "index.html"];
  let fields = 0;
  const found = {};
  for (const name of files) {
    const text = readFileSync(join(STATIC, name), "utf-8");
    fields += [...text.matchAll(FIELD)].length;
    const bad = untied(text);
    if (bad.length) found[name] = bad;
  }
  expect(fields).toBeGreaterThan(50);                                  // the reading itself finds the page's fields
  expect(found).toEqual({});
});

test("the reading catches each way a field goes untied", () => {
  expect(untied('<label>Title</label><input id="t">')).toHaveLength(1);              // a label beside it, no `for`
  expect(untied('<label for="u">Title</label><input id="t">')).toHaveLength(1);      // a `for` of another field
  expect(untied('<select id="s"></select>')).toHaveLength(1);                         // no label at all
  expect(untied('<label for="t">Title</label><input id="t">')).toEqual([]);
  expect(untied('<label><input type="checkbox" id="c"> On</label>')).toEqual([]);
  expect(untied('<input id="q" aria-label="Search">')).toEqual([]);
});

// The administrator's pages with forms, drawn as an organisation administrator sees them (their forms are an
// administrator's who may change the settings), and one employee's page.
const ANN = { id: "e1", email: "ann@example.test", full_name: "Ann Lee", department: "Finance", job_title: "Clerk",
              status: "active", hrs: 10, band: "Low", campaigns_scored: 1, outstanding: 0, needs_inperson: false,
              onboarded: true, two_step: true, assignments: [] };
const MODULE = { key: "phishing-101", title: "Phishing 101", kind: "onboarding", level: 1, active: true,
                 min_seconds: 60, pass_threshold: 0.7 };
const SETTINGS = { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                           onboarding_floor: 25, inperson_after_days: 14 } };
const COUNTRIES = { body: { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                            install_off: false, lookup: { provider: "IPinfo Lite", service: false } } };
let server = null;
beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (server) expect(server.unexpected).toEqual([]);
  server = null;
  unloadPortal();
  vi.useRealTimers();
});
// each field of the view with the words that name it
const names = () => [...document.querySelectorAll("#view input, #view select, #view textarea")].map((f) => [f.id,
  f.labels && f.labels.length ? f.labels[0].textContent.trim()
    : (f.getAttribute("aria-labelledby") || "").split(" ").map((id) => document.getElementById(id)?.textContent.trim())
      .join(" ") || f.getAttribute("aria-label") || ""]);
async function go(name) {
  [...document.querySelectorAll("#sideNav button")].find((b) => b.textContent.trim() === name).click();
  await wait(200);
}

test("drawn, each field of the administrator's forms is named by its own label's words", async () => {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          "GET /api/portal/admin/employees": { body: [ANN] },
                          "GET /api/portal/admin/employees/e1": { body: ANN },
                          "GET /api/portal/admin/policies": { body: [] },
                          "GET /api/portal/admin/modules": { body: [MODULE] },
                          "GET /api/portal/admin/ticket-config": { body: { enabled: false } },
                          "GET /api/portal/admin/tickets": { body: [] },
                          "GET /api/portal/admin/settings": SETTINGS,
                          "GET /api/portal/admin/sign-in-countries": COUNTRIES });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  const seen = {};
  for (const name of ["Policies", "Modules", "Ticketing", "Settings"]) {
    await go(name);
    for (const [id, words] of names()) seen[id] = words;
  }
  await go("Employees");
  [...document.querySelectorAll("#admbody tbody tr button")].find((b) => b.textContent.trim() === "View").click();
  await wait(200);
  for (const [id, words] of names()) seen[id] = words;
  // the list's card is headed "Assign a module" for the eye: its label is for a screen reader only
  expect(document.getElementById("asgMod").labels[0].classList.contains("sr-only")).toBe(true);
  expect(Object.entries(seen).filter(([, words]) => !words)).toEqual([]);
  expect(seen).toMatchObject({
    pcTitle: "Title (required)", pcVer: "Version", pcMod: "Remediation module", pcBody: "Body (HTML allowed)",
    puTitle: "Title (required)", puVer: "Version", puMod: "Remediation module",
    puFile: "File (PDF/DOCX/...) (required)",
    mKey: "Key (unique) (required)", mTitle: "Title (required)", mKind: "Kind", mLevel: "Level (remediation ladder)",
    mMin: "Min seconds (dwell)", mPass: "Pass threshold (0-1)", mRes: "Resource URL (optional)",
    mVid: "Video embed URL (optional, e.g. YouTube /embed/...)", mDesc: "Description",
    mLesson: "Lesson (HTML allowed)", mQ: "Questions (JSON array)",
    tUrl: "Webhook URL", tHName: "Auth header name (optional)", tHVal: "Auth header value", tLabel: "System label",
    sUrl: "PhishAwareness URL", sTid: "Tenant ID", sToken: "Service token (set - blank keeps it)",
    sFloor: "Onboarding baseline HRS (Moderate ~ 25-49)", sDays: "Days elevated before in-person + ticket",
    asgMod: "Module to assign",
  });
});
