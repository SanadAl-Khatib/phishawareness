// Phase 8, chat 57 - the confirming review's F57-2 (the front ends, LOW): a note's Dismiss, both of the console's rules
// (N1947, N1948). A pointer's press leaves the page where it is (N1750) - (a) and where the focus came into the stack
// from nowhere, or that place was drawn again meanwhile, nothing took it: it fell to the page body, where a person's
// place is lost. Now the screen's heading takes it, without scrolling (the console's hooks.focusBack - N1948). (b)
// TalkBack's double-tap sends a pointerdown of its own - a virtual one: 1 x 1, a "mouse", no pressure (React Aria's
// isVirtualPointerEvent; the console's virtualPointer) - so its press counted as a pointer's. A virtual pointer now
// counts as none (N1969 with the console's N1947): a screen reader's press goes the keyboard's way back - where the
// focus came from, scrolled into view, else the heading. A pointer of no size counts as virtual too - but not on
// Android, where a finger's touch can have none.
import process from "node:process";
import { loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const ADMIN = { id: "pa-1", email: "boss@acme.test", role: "org_admin", tenant_id: "t1" };
const READS = {
  "GET /api/portal/admin/auth/session": session(ADMIN),
  "GET /api/portal/admin/overview": { body: { by_status: {}, employees: 1, modules: 1, flagged: [], recent_tickets: [],
                                              pending_escalations: [] } },
  "GET /api/portal/admin/modules": { body: [] },
};
let server, page;

const TZ = process.env.TZ;
beforeEach(() => {
  process.env.TZ = "UTC";
  vi.useFakeTimers();
  vi.setSystemTime(Date.parse("2026-12-05T09:00:00Z"));
});
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.restoreAllMocks();
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1");
const dismissOf = (words) => [...$("toasts").querySelectorAll(".toast")]
  .find((t) => t.querySelector("span").textContent === words).querySelector("button");
const syncButton = () => $("view").querySelector('[data-act="Adm.sync"]');
async function admin() {
  server = portalServer(READS);
  page = loadPortal();
  page.App.boot();
  page.App.enter("admin");
  await wait(200);
}
// F8 pressed where the focus is: the newest Dismiss takes it (A56-2)
function f8() {
  (document.activeElement || document.body).dispatchEvent(new KeyboardEvent("keydown", { key: "F8", bubbles: true,
                                                                                         cancelable: true }));
}
// The pointer that went down - its fields as the browser gives them (a MouseEvent's `detail` is 0)
const TALKBACK = { width: 1, height: 1, pressure: 0, pointerType: "mouse" };      // TalkBack's double-tap
const NO_SIZE = { width: 0, height: 0, pressure: 0, pointerType: "touch" };       // a screen reader's - or a finger's
const MOUSE = { width: 1, height: 1, pressure: 0.5, pointerType: "mouse" };       // a mouse's button pressed
// a press on the button's mark: the pointer goes down there, then the click comes with a count
function press(x, fields) {
  const mark = x.querySelector("span");
  const down = new MouseEvent("pointerdown", { bubbles: true, cancelable: true });
  for (const [k, v] of Object.entries(fields)) Object.defineProperty(down, k, { value: v });
  mark.dispatchEvent(down);
  mark.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
}

describe("(a) a pointer's press with nowhere to go back to: the screen's heading, without scrolling - never the page "
  + "body (N1948)", () => {
  test("the focus came into the stack from nowhere", async () => {
    await admin();
    page.App.toast("Module created.");
    document.activeElement.blur();
    dismissOf("Module created.").focus();                 // a mouse's press puts the focus on the button
    const head = vi.spyOn(h1(), "focus");
    press(dismissOf("Module created."), MOUSE);
    expect(document.activeElement).toBe(h1());
    expect(head).toHaveBeenCalledWith({ preventScroll: true });
  });

  test("the control it came from was drawn again meanwhile (gone from the page)", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    dismissOf("Module created.").focus();
    from.remove();
    const head = vi.spyOn(h1(), "focus");
    press(dismissOf("Module created."), MOUSE);
    expect(document.activeElement).toBe(h1());
    expect(head).toHaveBeenCalledWith({ preventScroll: true });
  });
});

describe("(b) a virtual pointer - a screen reader's - counts as none: the keyboard's way back (N1947)", () => {
  test("TalkBack's 1 x 1 \"mouse\" with no pressure, the Dismiss reached with F8 from a control: back on it, brought "
    + "into view", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    f8();
    const back = vi.spyOn(from, "focus");
    press(dismissOf("Module created."), TALKBACK);
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: false });
  });

  test("TalkBack's, the Dismiss reached with F8 from nowhere: the screen's heading, brought into view", async () => {
    await admin();
    page.App.toast("Module created.");
    document.activeElement.blur();
    f8();
    const head = vi.spyOn(h1(), "focus");
    press(dismissOf("Module created."), TALKBACK);
    expect(document.activeElement).toBe(h1());
    expect(head).toHaveBeenCalledWith();
  });

  test("a pointer of no size (not on Android): the keyboard's", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    f8();
    const back = vi.spyOn(from, "focus");
    press(dismissOf("Module created."), NO_SIZE);
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: false });
  });
});

describe("a real pointer's press stays a pointer's (N1750, as before)", () => {
  test("a pointer of no size on Android - a finger's touch can have none: back without scrolling", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Linux; Android 15; Pixel 9) Chrome/131.0");
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    dismissOf("Module created.").focus();
    const back = vi.spyOn(from, "focus");
    press(dismissOf("Module created."), NO_SIZE);
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
  });

  test("a mouse (1 x 1, with pressure): back without scrolling", async () => {
    await admin();
    page.App.toast("Module created.");
    const from = syncButton();
    from.focus();
    dismissOf("Module created.").focus();
    const back = vi.spyOn(from, "focus");
    press(dismissOf("Module created."), MOUSE);
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
  });
});
