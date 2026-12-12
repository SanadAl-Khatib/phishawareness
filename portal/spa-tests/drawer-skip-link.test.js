// Phase 8, item 8b: while the phone's drawer is open, the skip link is out of the way. It sits outside the shell -
// Tab's first stop - and the page it skips to is inert while the drawer is open (#view; main itself is not - it
// holds the page's messages, B2-1 / RS2): pressed then, it would lead nowhere. So it is inert with the page behind
// the drawer (as the console's), and back when it closes.
import { employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const $ = (id) => document.getElementById(id);
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});
async function employee(options) {
  server = portalServer({ "GET /api/portal/auth/session": session(), ...employeePages() });
  const page = loadPortal(options);
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
}

test("on a phone: inert while the drawer is open, reachable again once it closes", async () => {
  await employee({ phone: true });
  expect($("skipLink").hasAttribute("inert")).toBe(false);
  $("menuBtn").click();
  expect([$("view").hasAttribute("inert"), $("skipLink").hasAttribute("inert")]).toEqual([true, true]);
  $("scrim").click();
  expect([$("view").hasAttribute("inert"), $("skipLink").hasAttribute("inert")]).toEqual([false, false]);
});

test("on a wider screen it is never inert", async () => {
  await employee({ phone: false });
  $("menuBtn").click();
  expect($("skipLink").hasAttribute("inert")).toBe(false);
});
