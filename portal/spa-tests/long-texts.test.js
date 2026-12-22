// The final security review's po-app-8: a policy's text or a lesson longer than the portal keeps was cut short on the
// server while the page said "Published". The server refuses it now; the page says so at the field before it is sent -
// how long it is, the most there may be, the way out - and what was typed stays.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { button, buttonsIn, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const BOSS = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "T1" };
const MOST = 100_000;
const POLICY = "POST /api/portal/admin/policies", MODULE = "POST /api/portal/admin/modules";
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
const $ = (id) => document.getElementById(id);
async function admin(page) {
  server = portalServer({ "GET /api/portal/admin/auth/session": session(BOSS),
    "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 2, modules: 2, flagged: [], recent_tickets: [],
                                                pending_escalations: [] } },
    "GET /api/portal/admin/modules": { body: [] }, "GET /api/portal/admin/policies": { body: [] },
    [POLICY]: { body: { assigned_remediation_to: 0 } }, [MODULE]: { body: {} } });
  const app = loadPortal();
  app.App.boot();
  app.App.enter("admin");
  await wait(200);
  buttonsIn($("view")).find((b) => b.textContent.trim() === page).click();
  await wait(200);
}
async function press(el) {
  el.focus();
  el.click();
  await wait(200);
}
const FORMS = [
  ["a policy", { page: "Policies", fill: () => { $("pcTitle").value = "Long"; }, field: "pcBody", send: "Publish policy",
    request: POLICY, key: "body_html", or: " or upload it as a document" }],
  ["a lesson", { page: "Modules", fill: () => { $("mKey").value = "long"; $("mTitle").value = "Long"; },
    field: "mLesson", send: "Create module", request: MODULE, key: "lesson_html", or: "" }],
];

describe.each(FORMS)("%s", (_, it) => {
  test("one character too many: said at its field, nothing sent, the text stays", async () => {
    await admin(it.page);
    it.fill();
    const text = "a".repeat(MOST + 1);
    $(it.field).value = text;
    await press(button(it.send));
    const said = `This text is 100,001 characters long and the most is 100,000 - shorten it${it.or}.`;
    expect($(`${it.field}-error`).textContent).toBe(said);
    expect(region("oops")).toBe(said);
    expect($(it.field).getAttribute("aria-invalid")).toBe("true");
    expect($(it.field).getAttribute("aria-describedby")).toBe(`${it.field}-error`);
    expect(document.activeElement).toBe($(it.field));
    expect($(it.field).value).toBe(text);
    expect(server.sent(it.request)).toHaveLength(0);
  });

  test("the longest there may be is sent whole - counted as the server counts, an emoji as one", async () => {
    await admin(it.page);
    it.fill();
    const text = "a".repeat(MOST - 1) + "\u{1F600}";
    $(it.field).value = text;
    await press(button(it.send));
    expect(server.sent(it.request)[0].json()[it.key]).toBe(text);
  });
});

test("the page's most is the server's own (portal/app/sanitize.py)", () => {
  const python = readFileSync(join(process.cwd(), "..", "portal", "app", "sanitize.py"), "utf-8");
  expect(python).toMatch(/^MAX_HTML = 100_000\b/m);
});
