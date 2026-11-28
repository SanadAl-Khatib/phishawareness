// FX40, the portal page's half (Phase 7b's a11y review A5 and React review R1, N457): Enter in the country
// picker's search never sends "Allow until". By HTML's implicit submission, Enter in a text field clicks its form's
// default button - here "Allow": an administrator who typed "canad" and pressed Enter to pick Canada gave the
// allowance at once with what was ticked so far (the employee emailed, the entry marked reviewed) - and Canada was
// never allowed. Enter in the search sends nothing now; Allow - or Enter in another field of the form - sends.
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const ALLOW = (id) => `POST /api/portal/admin/activity/review/${id}/allow`;
const OVERVIEW = { body: { by_status: {}, employees: 0, modules: 0, flagged: [], recent_tickets: [],
                           pending_escalations: [] } };
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const US = { code: "US", name: "United States (US)" };
const ANN = { id: "e1", account: "ann@example.test", kind: "blocked_country", high: true, browser: "Firefox",
              network: "203.0.113.0/24", at: "2026-11-19T08:15:00+00:00", count: 1, reviewed_at: null,
              reviewed_by: null, note: null, country: { files: US, lookup: null, outside: [US] }, allowances: [] };
const ALLOWED = { body: { status: "allowed", allowance: { id: "a1", scope: "listed", countries: ["US", "CA"],
                                                         until: "2026-11-26T23:00:00+00:00",
                                                         granted_by: "boss@acme.test" } } };
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(T0);
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const text = (el) => el.textContent.replace(/\s+/g, " ").trim();
async function tap(label, root = $("view")) {
  const b = [...root.querySelectorAll("button")].find((x) => x.textContent.trim() === label);
  if (!b) throw new Error(`no button "${label}"`);
  b.focus();
  b.click();
  await wait(200);
}
async function allowDialog() {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), "GET /api/portal/admin/overview": OVERVIEW,
                          "GET /api/portal/admin/activity": { body: [] },
                          "GET /api/portal/admin/activity/review": { body: { entries: [ANN] } },
                          [ALLOW("e1")]: ALLOWED });
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
  await tap("Activity");
  await tap("Allow until");
}
function choose(value) {
  const radio = document.querySelector(`input[name="allow-scope"][value="${value}"]`);
  radio.click();
  radio.dispatchEvent(new Event("change", { bubbles: true }));
}
function find(typed) {
  const f = $("allow-find");
  f.focus();
  f.value = typed;
  f.dispatchEvent(new Event("input", { bubbles: true }));
}
const boxes = (root) => [...root.querySelectorAll('input[name="allow-country"]')]
  .map((b) => `${text(b.closest("label"))}${b.checked ? " [x]" : ""}`);
const sent = () => server.sent(ALLOW("e1")).map((r) => r.json());
// Enter in a field, as a browser runs it: a keydown at the field; unless the page cancelled it - or it ended an
// IME's composition (the IME's Enter sends nothing) - HTML's implicit submission: the form's default button (its
// first submit button) is clicked.
async function pressEnter(field, init = {}) {
  field.focus();
  const key = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, ...init });
  field.dispatchEvent(key);
  if (!key.defaultPrevented && !init.isComposing) field.form.querySelector('button[type="submit"]').click();
  await wait(200);
  return key;
}

describe("Enter in the country picker's search (FX40, A5 / R1)", () => {
  test("sends nothing: the dialog stays, nothing more is ticked, the focus stays in the search", async () => {
    await allowDialog();
    choose("chosen");
    find("canad");
    const key = await pressEnter($("allow-find"));
    expect(sent()).toEqual([]);                                   // was: {scope: "chosen", countries: ["US"]} at once
    expect(key.defaultPrevented).toBe(true);
    expect($("allow-dlg").open).toBe(true);
    expect(boxes($("allow-listed"))).toEqual(["United States (US) [x]"]);
    expect(boxes($("allow-matches"))).toEqual(["Canada (CA)"]);     // found - ticked by its own box
    expect(document.activeElement).toBe($("allow-find"));
    expect($("allow-err").textContent).toBe("");
  });

  test("then Canada ticked and Allow pressed: both countries go", async () => {
    await allowDialog();
    choose("chosen");
    find("canad");
    await pressEnter($("allow-find"));
    const ca = document.querySelector('input[name="allow-country"][value="CA"]');
    ca.click();
    ca.dispatchEvent(new Event("change", { bubbles: true }));
    $("allow-dlg").querySelector('button[type="submit"]').click();
    await wait(200);
    expect(sent()).toEqual([{ scope: "chosen", countries: ["US", "CA"], until: "2026-11-26" }]);
    expect($("allow-dlg").open).toBe(false);
  });

  test("Enter in another field of the form still sends it - the date, your code", async () => {
    await allowDialog();
    await pressEnter($("allow-date"));
    expect(sent()).toEqual([{ scope: "these", until: "2026-11-26" }]);
    await tap("Allow until");
    choose("any");
    $("allow-code").value = "123456";
    await pressEnter($("allow-code"));
    expect(sent()).toHaveLength(2);
    expect(sent()[1]).toEqual({ scope: "any", until: "2026-11-26", code: "123456" });
  });

  test("an Enter that ends an IME's composition is the IME's: the page does not cancel it", async () => {
    await allowDialog();
    choose("chosen");
    find("can");
    const key = await pressEnter($("allow-find"), { isComposing: true });
    expect(key.defaultPrevented).toBe(false);
    expect(sent()).toEqual([]);
  });
});
