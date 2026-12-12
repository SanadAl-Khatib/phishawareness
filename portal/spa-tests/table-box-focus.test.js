// Phase 8 chat 59, second fix round - the eighth look's B8-LB-2 (B7-1's twin in the portal; seen in Firefox and
// Chrome): at about 736 px the administrator's Employees table cuts its last column and each "View" the keyboard
// focuses stays mostly outside its box - a browser does not scroll a control that is partly in view (26 of 60 px in
// sight). The console's cure, built for the portal's table boxes: a control that takes the focus inside a table's
// scroll box (or a lesson's wide box) is brought WHOLLY into the box's sight, its focus ring with it (4 px: 2 of
// outline, 2 of offset), the box alone scrolling, never the page - unless the focus came with a pointer's PRESS: from
// its pointerdown until its click, or its pointercancel, or a moment after its pointerup when no click comes. A key
// press ends that at once. A finger's tap gives the focus between its pointerup and its click - still the press's.
// jsdom has no layout: the rectangles are given here.
import { loadPortal, portalServer, signedOut, unloadPortal, wait } from "./harness.js";

let server, page, box, scrolled;

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  expect(server.unexpected).toEqual([]);
  unloadPortal();
  vi.useRealTimers();
});

const rect = (left, width) => ({ left, right: left + width, width, top: 100, bottom: 140, height: 40, x: left, y: 100 });
// a table's box from the page's own scrollBox(): its inside 40-318 (278 px), three buttons; `at` their left edges
async function table(...at) {
  server = portalServer({ "GET /api/portal/auth/session": signedOut() });
  page = loadPortal();
  page.App.boot();
  await wait(100);
  page.App.view().innerHTML = page.App.scrollBox({ label: "Employees" })
    + `<table><tr>${at.map((_, i) => `<td><button type="button">View ${i}</button></td>`).join("")}</tr></table></div>`;
  box = page.App.view().querySelector(".table-scroll");
  box.getBoundingClientRect = () => rect(40, 278);
  Object.defineProperty(box, "clientWidth", { value: 278 });
  Object.defineProperty(box, "clientLeft", { value: 0 });
  scrolled = 0;
  Object.defineProperty(box, "scrollLeft", { get: () => scrolled, set: (v) => { scrolled = v; } });
  const buttons = [...box.querySelectorAll("button")];
  buttons.forEach((b, i) => { b.getBoundingClientRect = () => rect(at[i] - scrolled, 60); });
  return buttons;
}
const press = (el, type) => el.dispatchEvent(new Event(type, { bubbles: true, cancelable: true }));
const key = (k = "Tab") => document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: k, bubbles: true }));

test("the keyboard's focus on a control partly out on the right: the box scrolls just enough - the control and its "
  + "ring wholly inside", async () => {
  const [, view] = await table(100, 280);                      // 280-340: 38 of its 60 px in sight (to 318)
  key();
  view.focus();
  expect(scrolled).toBe(340 + 4 - 318);                         // 26
});

test("... partly out on the left: back just enough; wholly in sight: nothing moves; the box itself: nothing", async () => {
  const [first, second] = await table(42, 120);
  scrolled = 10;                                               // the first now at 32-92: 8 px out on the left
  key();
  first.focus();
  expect(scrolled).toBe(10 + (32 - 4 - 40));                    // back 12 px (a browser stops it at 0, the start)
  scrolled = 0;
  key();
  second.focus();
  expect(scrolled).toBe(0);
  key();
  box.focus();
  expect(scrolled).toBe(0);
});

test("a control wider than the box: its start is brought in", async () => {
  const [wide] = await table(300);
  wide.getBoundingClientRect = () => rect(300 - scrolled, 400);
  key();
  wide.focus();
  expect(scrolled).toBe(300 - 4 - 40);
});

test("a mouse press: the focus it gives moves nothing - the box stays where the person put it", async () => {
  const [, view] = await table(100, 280);
  press(view, "pointerdown");
  view.focus();
  press(view, "pointerup");
  press(view, "click");
  expect(scrolled).toBe(0);
});

test("a finger's tap: the focus comes between its pointerup and its click - still the press's: nothing moves", async () => {
  const [, view] = await table(100, 280);
  press(view, "pointerdown");
  await wait(120);
  press(view, "pointerup");
  await wait(30);                                              // the compatibility mousedown: the focus
  view.focus();
  press(view, "click");
  expect(scrolled).toBe(0);
});

test("after the click a script's focus is no press's: brought into sight (B7-1's cure for a script's focus)", async () => {
  const [, view] = await table(100, 280);
  press(view, "pointerdown");
  press(view, "pointerup");
  press(view, "click");
  view.focus();
  expect(scrolled).toBe(26);
});

test("a press that ends in no click: over a moment after its pointerup - a later focus is brought into sight; one "
  + "within that moment is not", async () => {
  const [first, view] = await table(100, 280);
  press(first, "pointerdown");
  press(first, "pointerup");
  await wait(200);
  view.focus();
  expect(scrolled).toBe(0);
  first.focus();
  await wait(1_000);
  view.focus();
  expect(scrolled).toBe(26);
});

test("a key press ends a press on its way at once: the keyboard's focus is brought into sight", async () => {
  const [first, view] = await table(100, 280);
  first.focus();
  press(first, "pointerdown");
  key();
  view.focus();
  expect(scrolled).toBe(26);
});

test("a pointercancel ends it too (a touch that became a scroll)", async () => {
  const [, view] = await table(100, 280);
  press(view, "pointerdown");
  press(view, "pointercancel");
  view.focus();
  expect(scrolled).toBe(26);
});
