// Phase 8 chat 59, N2404 (the manager's call for both apps; the front ends' review F58r-4 and F58r-6): while the page is
// covered, a key whose target is outside the cover and the code to go on reaches no handler of the page - at keydown,
// keyup and keypress, as before - and its DEFAULT is cancelled only where it could press, type into or change something
// hidden: an element of the page other than the body or <html> that kept the focus. Tab keeps its default (the browser
// moves the focus into what is shown). A key with the focus on the body keeps its default: F5 and Ctrl+R reload.
import { deferred, employeePages, loadPortal, portalServer, session, unloadPortal, wait } from "./harness.js";

const SESSION = "GET /api/portal/auth/session";
const covered = () => document.documentElement.hasAttribute("data-away");
let server;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

// an employee's page back from the cache, covered, its session question not answered yet
async function coveredPage() {
  server = portalServer({ [SESSION]: session(), ...employeePages() });
  const page = loadPortal();
  page.App.boot();
  page.App.enter("employee");
  await wait(200);
  const waiting = deferred();
  server.on(SESSION, () => waiting.promise);
  window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true }));
  window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
  await wait(200);
  expect(covered()).toBe(true);
  return page;
}
const press = (el, type, key, extra = {}) => {
  const ev = new KeyboardEvent(type, { key, bubbles: true, cancelable: true, ...extra });
  el.dispatchEvent(ev);
  return ev;
};
function heardBy() {
  const heard = vi.fn();
  for (const type of ["keydown", "keyup", "keypress"]) document.addEventListener(type, heard);
  return { heard, done() { for (const type of ["keydown", "keyup", "keypress"]) document.removeEventListener(type, heard); } };
}

test("the focus on the body: F5 and Ctrl+R keep their default (the browser reloads) - no handler of the page hears "
  + "them", async () => {
  await coveredPage();
  document.activeElement.blur();
  expect(document.activeElement).toBe(document.body);
  const { heard, done } = heardBy();
  expect(press(document.body, "keydown", "F5").defaultPrevented).toBe(false);
  expect(press(document.body, "keydown", "r", { ctrlKey: true }).defaultPrevented).toBe(false);
  expect(press(document.body, "keyup", "r", { ctrlKey: true }).defaultPrevented).toBe(false);
  expect(press(document.documentElement, "keydown", "F5").defaultPrevented).toBe(false);
  expect(heard).not.toHaveBeenCalled();
  done();
});

test("a hidden control that kept the focus: Enter, Space and a letter do nothing - at keydown, keyup and keypress",
  async () => {
    await coveredPage();
    const hidden = document.querySelector("#sideNav button");
    const { heard, done } = heardBy();
    expect(press(hidden, "keydown", "Enter").defaultPrevented).toBe(true);
    expect(press(hidden, "keyup", " ").defaultPrevented).toBe(true);
    expect(press(hidden, "keypress", "a").defaultPrevented).toBe(true);
    expect(press(hidden, "keydown", "F5").defaultPrevented).toBe(true);   // the page's element: held, whatever key
    expect(heard).not.toHaveBeenCalled();
    done();
  });

test("Tab keeps its default from a hidden control too - the browser moves the focus into what is shown", async () => {
  await coveredPage();
  const hidden = document.querySelector("#sideNav button");
  const { heard, done } = heardBy();
  expect(press(hidden, "keydown", "Tab").defaultPrevented).toBe(false);
  expect(heard).not.toHaveBeenCalled();
  done();
});
