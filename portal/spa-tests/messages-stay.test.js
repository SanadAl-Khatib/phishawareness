// Phase 8, RP4 (the portal page's accessibility review, MEDIUM; older than Phase 8), its second half: what a person must
// act on was only a toast - heard once, politely, seen 2.6 s at the screen's corner, never brought back. The checks of
// the administrator's forms now say each problem at its own field (its error line, the field marked, the first one
// focused and heard - as the sign-in forms' checks do), and the required fields say they are; the test ticket's and
// the connection test's results stay in the page's message line (a failure as an alert), as does "Lesson timer
// paused" (employee-page-late.test.js). The toast is left for "done".
import process from "node:process";
import { buttonsIn, loadPortal, portalServer, region, session, unloadPortal, wait, withF8 } from "./harness.js";

const SETTINGS = { body: { pa_base_url: "https://pa.acme.test", pa_tenant_id: "T-1", pa_service_token_set: true,
                           onboarding_floor: 25, inperson_after_days: 14 } };
const COUNTRIES = { body: { mode: "off", countries: [], time_zone: null, second_source: false, read_at: null,
                            install_off: false, lookup: { provider: "IPinfo Lite", service: false } } };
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
async function admin(routes = {}) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session({ id: "pa-1", email: "boss@acme.test",
                                                                          role: "org_admin", tenant_id: "t1" }),
                          "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 0, modules: 0,
                                                                      flagged: [], recent_tickets: [],
                                                                      pending_escalations: [] } },
                          "GET /api/portal/admin/policies": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
                          "GET /api/portal/admin/ticket-config": { body: { enabled: true, webhook_url: "https://x.test" } },
                          "GET /api/portal/admin/tickets": { body: [] },
                          "GET /api/portal/admin/settings": SETTINGS, "GET /api/portal/admin/sign-in-countries": COUNTRIES,
                          ...routes });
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
const go = (name) => press([...$("sideNav").querySelectorAll("button")].find((b) => b.textContent.trim() === name));
const tap = (words) => press(buttonsIn($("view")).find((b) => b.textContent.trim() === words));
// a field's problem as it is shown: its error line's words, marked invalid, the line tied to it
const problem = (id) => {
  const f = $(id);
  const line = $(`${id}-error`);
  expect((f.getAttribute("aria-describedby") || "").split(" ")).toContain(`${id}-error`);
  return [line.textContent, f.getAttribute("aria-invalid")];
};

test("Publish policy with no title: said at the Title field, which takes the focus - nothing sent, no toast", async () => {
  await admin({ "POST /api/portal/admin/policies": { body: { assigned_remediation_to: 0 } } });
  await go("Policies");
  expect($("pcTitle").required).toBe(true);
  await tap("Publish policy");
  expect(problem("pcTitle")).toEqual(["Title required.", "true"]);
  expect(document.activeElement).toBe($("pcTitle"));
  expect(region("oops")).toBe("Title required.");                       // heard (shown at the field)
  expect(region("toast")).toBe("");
  expect(server.sent("POST /api/portal/admin/policies")).toHaveLength(0);
  $("pcTitle").value = "Clean desk";
  await tap("Publish policy");
  expect(server.sent("POST /api/portal/admin/policies")).toHaveLength(1);
});

test("Upload & publish: each missing field said at itself, the first one focused; a right one's line emptied", async () => {
  await admin();
  await go("Policies");
  expect([$("puTitle").required, $("puFile").required]).toEqual([true, true]);
  await tap("Upload & publish");
  expect([problem("puTitle"), problem("puFile")]).toEqual([["Title required.", "true"], ["File required.", "true"]]);
  expect(document.activeElement).toBe($("puTitle"));
  $("puTitle").value = "Data handling";
  await tap("Upload & publish");
  expect([problem("puTitle"), problem("puFile")]).toEqual([["", null], ["File required.", "true"]]);
  expect(document.activeElement).toBe($("puFile"));
  expect(region("toast")).toBe("");
});

test("Create module: no key, no title and questions that are no JSON list - each said at its field", async () => {
  await admin({ "POST /api/portal/admin/modules": { body: {} } });
  await go("Modules");
  expect([$("mKey").required, $("mTitle").required]).toEqual([true, true]);
  $("mQ").value = "not json";
  await tap("Create module");
  expect([problem("mKey"), problem("mTitle"), problem("mQ")]).toEqual([["Key required.", "true"],
    ["Title required.", "true"], ["Questions must be a valid JSON array.", "true"]]);
  expect(document.activeElement).toBe($("mKey"));                       // the first, in the form's order
  $("mKey").value = "remediation-desk";
  $("mTitle").value = "Clean desk";
  await tap("Create module");
  expect([problem("mKey"), problem("mTitle"), problem("mQ")])
    .toEqual([["", null], ["", null], ["Questions must be a valid JSON array.", "true"]]);
  expect(document.activeElement).toBe($("mQ"));
  expect(server.sent("POST /api/portal/admin/modules")).toHaveLength(0);
  $("mQ").value = "[]";
  await tap("Create module");
  expect(server.sent("POST /api/portal/admin/modules")).toHaveLength(1);
  // "done" stays a toast - the tab's first: heard with how to reach its Dismiss (A56-2, N1959)
  expect(region("toast")).toBe(withF8("Module created."));
});

test("the test ticket's result stays in the message line - a failure as an alert", async () => {
  await admin({ "POST /api/portal/admin/ticket-config/test": [{ body: { ok: false, reason: "timeout" } },
                                                              { body: { ok: true } }] });
  await go("Ticketing");
  await tap("Send test ticket");
  expect(region("oops")).toBe("Test ticket failed: timeout");
  await wait(10_000);                                                    // long past a toast's 2.6 s
  expect(region("oops")).toBe("Test ticket failed: timeout");
  await tap("Send test ticket");
  expect(region("say")).toBe("Test ticket sent.");
  expect(region("toast")).toBe("");
});

test("the connection test's result stays in the message line - a failure as an alert", async () => {
  await admin({ "POST /api/portal/admin/settings/test": [{ body: { ok: false, error: "no answer" } },
                                                         { body: { ok: true, employees: 12 } }] });
  await go("Settings");
  await tap("Test connection");
  expect(region("oops")).toBe("Connection test failed: no answer");
  await tap("Test connection");
  expect(region("say")).toBe("Connected (12 employees).");
  await wait(10_000);
  expect(region("say")).toBe("Connected (12 employees).");
  expect(region("toast")).toBe("");
});
