// Phase 8, the small re-review's A-2 (accessibility - the console's A-4, with its A-7 / N1918): a toast stays until its
// Dismiss is pressed (N1512) and on every page chosen after it (N1750) - and the stack is last in the Tab order: a
// keyboard user cleared a toast only by Tabbing through every control of the page shown, three times for three. Now F8
// takes the focus to the newest toast's Dismiss from anywhere in the page that is not held out of reach (the phone's
// open drawer, a modal dialog); that one button says so (aria-keyshortcuts); and a screen reader hears it once, before
// it is needed: the first toast said in the tab says "Press F8 to reach Dismiss." after its words - again once the tab
// has moved on (a sign-out, the next sign-in), never with each toast. A toast never said (gone within its 100 ms) does
// not use the words up. The way back is the Dismiss's own (N1512): by keyboard, where F8 was pressed.
import process from "node:process";
import { buttonsIn, loadPortal, portalServer, region, session, unloadPortal, wait } from "./harness.js";

const T0 = Date.parse("2026-12-05T09:00:00Z");
const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const ADM_SESSION = "GET /api/portal/admin/auth/session";
const READS = {
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 0, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/employees": { body: [] }, "GET /api/portal/admin/modules": { body: [] },
  "GET /api/portal/admin/policies": { body: [] },
  "GET /api/portal/admin/activity": { body: [] },
  "GET /api/portal/admin/activity/review": { body: { entries: [{ id: "e1", account: "ann@example.test",
    kind: "copied_device", high: true, browser: "Firefox", network: "203.0.113.0/24", at: "2026-12-05T08:15:00+00:00",
    count: 1, reviewed_at: null, reviewed_by: null, note: null }] } },
  "POST /api/portal/admin/auth/logout": { status: 204 },
};
const HINT = "Press F8 to reach Dismiss.";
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
const dismissals = () => [...$("toasts").querySelectorAll(".toast-x")];           // the newest first
const keyed = () => dismissals().map((x) => x.getAttribute("aria-keyshortcuts"));
async function admin({ phone = false } = {}) {
  server = portalServer({ [ADM_SESSION]: session(ADMIN), ...READS });
  page = loadPortal({ phone });
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
async function go(name) {
  [...$("sideNav").querySelectorAll("button")].find((b) => text(b) === name || text(b).startsWith(`${name},`)).click();
  await wait(200);
}
// a key at the focused element, as the browser sends it: true when the page took it (prevented its default)
function key(name, mods = {}) {
  const ev = new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true, ...mods });
  (document.activeElement || document.body).dispatchEvent(ev);
  return ev.defaultPrevented;
}

describe("F8 takes the focus to the newest toast's Dismiss (A56-2 - the console's A-4)", () => {
  test("from a field of the page: the focus on the newest Dismiss - the key is the page's", async () => {
    await admin();
    await go("Modules");
    page.App.toast("Policy published.");
    page.App.toast("Module created.");
    $("mTitle").focus();
    expect(key("F8")).toBe(true);
    expect(document.activeElement).toBe(dismissals()[0]);
    expect(document.activeElement.getAttribute("aria-label")).toBe("Dismiss: Module created.");
  });

  test("pressed by keyboard there, the toast goes and the focus is back in the field F8 was pressed in", async () => {
    await admin();
    await go("Modules");
    page.App.toast("Module created.");
    $("mTitle").focus();
    key("F8");
    document.activeElement.click();                   // Enter on it (a click with no count)
    expect(dismissals()).toEqual([]);
    expect(document.activeElement).toBe($("mTitle"));
  });

  test("only the newest Dismiss says F8 (aria-keyshortcuts) - also after one goes, and after a fourth pushes one out",
    async () => {
      await admin();
      page.App.toast("One.");
      page.App.toast("Two.");
      page.App.toast("Three.");
      expect(keyed()).toEqual(["F8", null, null]);
      dismissals()[0].dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
      expect(keyed()).toEqual(["F8", null]);
      page.App.toast("Four.");
      page.App.toast("Five.");
      expect(dismissals().map((x) => x.getAttribute("aria-label"))).toEqual(["Dismiss: Five.", "Dismiss: Four.",
                                                                            "Dismiss: Two."]);
      expect(keyed()).toEqual(["F8", null, null]);
    });

  test("no toast: F8 is left to the browser - nothing moves", async () => {
    await admin();
    await go("Modules");
    $("mTitle").focus();
    expect(key("F8")).toBe(false);
    expect(document.activeElement).toBe($("mTitle"));
  });

  test.each([["Ctrl", { ctrlKey: true }], ["Alt", { altKey: true }], ["Shift", { shiftKey: true }],
             ["Meta", { metaKey: true }]])("%s+F8: nothing - F8 alone", async (_, mods) => {
    await admin();
    await go("Modules");
    page.App.toast("Module created.");
    $("mTitle").focus();
    expect(key("F8", mods)).toBe(false);
    expect(document.activeElement).toBe($("mTitle"));
  });

  test("the phone's drawer open: the stack is out of reach - F8 does nothing, the focus stays in the drawer",
    async () => {
      await admin({ phone: true });
      page.App.toast("Module created.");
      $("menuBtn").click();
      const inDrawer = document.activeElement;
      expect($("rail").contains(inDrawer)).toBe(true);
      expect(key("F8")).toBe(false);
      expect(document.activeElement).toBe(inDrawer);
    });

  test("a dialog open (Mark reviewed): F8 does nothing - the dialog keeps the focus", async () => {
    await admin();
    await go("Activity");
    page.App.toast("Module created.");
    const mark = buttonsIn($("view")).find((b) => text(b) === "Mark reviewed");
    mark.focus();
    mark.click();
    await wait(200);
    expect($("review-dlg").open).toBe(true);
    const inDialog = document.activeElement;
    expect($("review-dlg").contains(inDialog)).toBe(true);
    expect(key("F8")).toBe(false);
    expect(document.activeElement).toBe(inDialog);
  });
});

describe("said once, before it is needed (A56-2 with the console's A-7 / N1918)", () => {
  test("the first toast said in the tab: its words, then the key - the next ones their words only; seen: words only",
    async () => {
      await admin();
      page.App.toast("Policy published.");
      await wait(150);
      expect(region("toast")).toBe(`Policy published. ${HINT}`);
      expect(text($("toasts"))).not.toContain("F8");                        // for a screen reader only
      expect(dismissals()[0].getAttribute("aria-label")).toBe("Dismiss: Policy published.");
      page.App.toast("Module created.");
      await wait(150);
      expect(region("toast")).toBe("Module created.");
      dismissals()[0].dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
      dismissals()[0].dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
      page.App.toast("Policy retired.");                                   // the stack emptied by Dismiss: still told
      await wait(150);
      expect(region("toast")).toBe("Policy retired.");
    });

  test("a toast gone before it was said (the sync's \"Syncing...\" replaced at once) does not use the words up",
    async () => {
      await admin();
      const syncing = page.App.toast("Syncing with PhishAwareness...");
      page.App.untoast(syncing);
      page.App.toast("Synced 3 employees, 0 change(s).");
      await wait(150);
      expect(region("toast")).toBe(`Synced 3 employees, 0 change(s). ${HINT}`);
    });

  test("the tab moved on - a sign-out, then the next sign-in: its first toast says the key again", async () => {
    await admin();
    page.App.toast("Policy published.");
    await wait(150);
    expect(region("toast")).toBe(`Policy published. ${HINT}`);
    $("logoutBtn").click();
    await wait(200);
    page.App.enter("admin");
    await wait(200);
    page.App.toast("Module created.");
    await wait(150);
    expect(region("toast")).toBe(`Module created. ${HINT}`);
  });
});
