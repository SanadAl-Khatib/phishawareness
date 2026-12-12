// Phase 8, the fix round of the re-review: the code review's C-5 - the axe helper (item 15) runs axe on real timers,
// and put the test's fake clock back with `vi.useFakeTimers()` alone: a NEW clock at the wall clock's time - the day
// the suite runs - so a test's fixed time (accessible-screens.test.js: 2026-11-19 09:00) jumped after each check, and
// its comment said the page's timers "do not run meanwhile" when they are dropped. Now the clock comes back at the
// time it had, and the comment says what is dropped.
import { expectAccessible } from "./axe.js";

const T0 = Date.parse("2026-11-19T09:00:00Z");
beforeEach(() => { document.title = "A page"; });
afterEach(() => {
  document.body.innerHTML = "";
  document.title = "";
  vi.useRealTimers();
});
const PAGE = "<main><h1>A page</h1><p>Its words.</p></main>";

test("on the test's fake clock: the same time after a check - not the day the suite runs", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(T0);
  document.body.innerHTML = PAGE;
  await expectAccessible();
  expect(vi.isFakeTimers()).toBe(true);
  expect(Date.now()).toBe(T0);
  await vi.advanceTimersByTimeAsync(60_000);
  expect(Date.now()).toBe(T0 + 60_000);                                // the test's clock goes on from there
});

test("on real timers: a check leaves them real", async () => {
  document.body.innerHTML = PAGE;
  await expectAccessible();
  expect(vi.isFakeTimers()).toBe(false);
});
