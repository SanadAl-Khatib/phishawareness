// Phase 8, the re-review's Y6 and the manager's N1015: five fields of the administrator's forms must be filled - a new
// policy's title, an uploaded policy's title and file, a new module's key and title - and since RP4b they carry
// `required`, which a screen reader says; but their visible labels were "Title", "File (PDF/DOCX/...)", "Key
// (unique)", and nothing told a sighted administrator they differ from Version, Remediation module or Description
// beside them until a check failed (WCAG 3.3.2). Now each says " (required)" in its label; a field that may be left
// empty does not.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
const words = (field) => field.labels[0].textContent.replace(/\s+/g, " ").trim();
async function page(name) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(ADMIN),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          "GET /api/portal/admin/policies": { body: [] }, "GET /api/portal/admin/modules": { body: [] } });
  const shown = loadPortal();
  shown.App.boot();
  shown.App.enter("admin");
  await wait(200);
  [...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name).click();
  await wait(200);
  return [...$("admbody").querySelectorAll("input, select, textarea")].filter((f) => f.labels && f.labels.length);
}

describe("a field that must be filled says so in its label (Y6)", () => {
  test.each([
    ["Policies", { pcTitle: "Title (required)", puTitle: "Title (required)", puFile: "File (PDF/DOCX/...) (required)" }],
    ["Modules", { mKey: "Key (unique) (required)", mTitle: "Title (required)" }],
  ])("%s: each required field's label ends \" (required)\"; no other field's says it", async (name, required) => {
    const fields = await page(name);
    expect(Object.fromEntries(fields.filter((f) => f.required).map((f) => [f.id, words(f)]))).toEqual(required);
    for (const f of fields.filter((x) => !x.required)) expect(words(f), f.id).not.toMatch(/required/i);
  });
});
