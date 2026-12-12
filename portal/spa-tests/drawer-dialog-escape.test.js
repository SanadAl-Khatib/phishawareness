// Phase 8, found by agent D2 (the c52 brief's item 5): on a phone a dialog can open over the open drawer - "Still
// there?" comes by the clock - and Escape there was also the drawer's: the document's listener closed the drawer behind
// the dialog and cancelled the key, so the dialog never heard it - "Still there?" stayed open, nobody stayed signed in,
// and the focus was sent to Menu under a modal. Now an Escape while a dialog is open is the dialog's alone: it does
// what the dialog says (Escape = stay signed in), and the drawer stays open behind it, the focus back where it was.
import { MIN, button, dialog, employeePages, loadPortal, portalServer, pressEscape, region, session, unloadPortal, wait }
  from "./harness.js";

const T0 = Date.parse("2026-10-10T09:00:00Z");
const SESSION = "GET /api/portal/auth/session";
const KEEP = "POST /api/portal/auth/session/keepalive";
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
const $ = (id) => document.getElementById(id);
const open = () => document.querySelector(".shell").classList.contains("drawer-open");
async function phoneSignedIn() {
  server = portalServer({ ...employeePages(), [SESSION]: session({ idleMin: 3 }), [KEEP]: session({ idleMin: 32 }) });
  const page = loadPortal({ phone: true });
  page.App.boot();
  page.App.enter("employee");
  await wait(0);
}

test("\"Still there?\" over the open drawer: Escape stays signed in, the drawer stays open, the focus back in it",
  async () => {
    await phoneSignedIn();
    $("menuBtn").click();
    const marked = $("sideNav").querySelector('[aria-current="page"]');
    expect([open(), document.activeElement]).toEqual([true, marked]);
    await wait(MIN + 1000);
    expect(dialog().open).toBe(true);
    expect(document.activeElement).toBe(button("Stay signed in", dialog()));
    server.on(SESSION, session({ idleMin: 30 }));
    pressEscape();
    await wait(200);
    expect(server.sent(KEEP)).toHaveLength(1);                        // Escape = stay: the dialog's own rule
    expect(dialog().open).toBe(false);
    expect(region("say")).toBe("You are still signed in.");
    expect(open()).toBe(true);                                        // the drawer behind it is left as it was
    expect(document.activeElement).toBe(marked);
  });

test("with no dialog open, Escape still closes the drawer and puts the focus on Menu", async () => {
  await phoneSignedIn();
  $("menuBtn").click();
  const key = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
  document.activeElement.dispatchEvent(key);
  expect(key.defaultPrevented).toBe(true);
  expect(open()).toBe(false);
  expect(document.activeElement).toBe($("menuBtn"));
});
