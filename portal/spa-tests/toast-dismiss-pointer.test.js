// Phase 8, chat 56 - the review's second part: A56c-3 (accessibility, LOW - the portal's half), with the manager's
// message of 02:00. A note's Dismiss pressed by a pointer leaves the page where it is (N1750): the focus goes back
// without scrolling - and one the press took from nowhere goes to the screen's heading without scrolling (chat 57,
// F57-2 - it was left there, on the page body; toast-dismiss-virtual.test.js). "A pointer's" was judged by the click's count
// (a mouse's click has one, a key's has none) - and some screen readers' presses carry a count too (NVDA or JAWS with
// Firefox, TalkBack): reading in browse mode, the focus nowhere, F8, then Enter on the newest Dismiss - the focus was
// left on the page body, where a screen reader's place falls away (the house's rule: never to the page body - A-12,
// T8). Now a press is a pointer's only when a pointer went down on that very button just before its click (N1969):
// any other press - a key's, a screen reader's - goes the keyboard's way back: where the focus came from, scrolled into
// view, or else the screen's heading.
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
  vi.useRealTimers();
  process.env.TZ = TZ;
});

const $ = (id) => document.getElementById(id);
const h1 = () => $("view").querySelector("h1");
const dismissOf = (words) => [...$("toasts").querySelectorAll(".toast")]
  .find((t) => t.querySelector("span").textContent === words).querySelector("button");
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
const counted = (el) => el.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
// a screen reader's press (NVDA or JAWS with Firefox): a click with a count, and no pointer went down
const readerPress = (x) => counted(x);
// a pointer's press: it goes down on what it hits - the button's mark - and the click comes with a count
function pointerPress(x) {
  const mark = x.querySelector("span");
  mark.dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true }));
  counted(mark);
}
// a key's press: the key on the button, then its click - no count
function keyPress(x) {
  x.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
  x.click();
}

describe("a screen reader's press (a count, no pointer down) goes the keyboard's way back (A56c-3)", () => {
  test("the Dismiss reached with F8 from nowhere (browse mode: the focus on the page body): the screen's heading - "
    + "never the page body", async () => {
    await admin();
    page.App.toast("Module created.");
    document.activeElement.blur();
    f8();
    expect(document.activeElement).toBe(dismissOf("Module created."));
    readerPress(dismissOf("Module created."));
    expect(document.activeElement).toBe(h1());
  });

  test("the Dismiss reached with F8 from a control of the page: back on it, brought into view as a key's",
    async () => {
      await admin();
      page.App.toast("Module created.");
      const from = $("view").querySelector('[data-act="Adm.sync"]');
      from.focus();
      f8();
      const back = vi.spyOn(from, "focus");
      readerPress(dismissOf("Module created."));
      expect(document.activeElement).toBe(from);
      expect(back).toHaveBeenCalledWith({ preventScroll: false });
    });

  test("a pointer went down on ANOTHER note's Dismiss, then this one is pressed with a count: not a pointer's - the "
    + "screen's heading", async () => {
    await admin();
    page.App.toast("Policy published.");
    page.App.toast("Module created.");
    dismissOf("Policy published.").querySelector("span")
      .dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true }));
    document.activeElement.blur();
    f8();
    readerPress(dismissOf("Module created."));
    expect(document.activeElement).toBe(h1());
  });
});

describe("a pointer's press - it went down on that very button - leaves the page where it is (N1750, as before)", () => {
  // from nowhere: the heading without scrolling - never the page body (F57-2, the console's N1948; it was the body)
  test("back where the focus was, without scrolling; from nowhere the heading, without scrolling", async () => {
    await admin();
    page.App.toast("Module created.");
    page.App.toast("Policy retired.");
    const from = $("view").querySelector('[data-act="Adm.sync"]');
    from.focus();
    dismissOf("Policy retired.").focus();                 // a mouse's press puts the focus on the button
    const back = vi.spyOn(from, "focus");
    pointerPress(dismissOf("Policy retired."));
    expect(document.activeElement).toBe(from);
    expect(back).toHaveBeenCalledWith({ preventScroll: true });
    document.activeElement.blur();
    dismissOf("Module created.").focus();
    const head = vi.spyOn(h1(), "focus");
    pointerPress(dismissOf("Module created."));
    expect(document.activeElement).toBe(h1());
    expect(head).toHaveBeenCalledWith({ preventScroll: true });   // the page stays where it is
  });

  test("a pointer went down on it, then a key pressed it (Enter): the key's - the screen's heading", async () => {
    await admin();
    page.App.toast("Module created.");
    document.activeElement.blur();
    f8();
    const x = dismissOf("Module created.");
    x.querySelector("span").dispatchEvent(new MouseEvent("pointerdown", { bubbles: true, cancelable: true }));
    keyPress(x);
    expect(document.activeElement).toBe(h1());
  });
});
