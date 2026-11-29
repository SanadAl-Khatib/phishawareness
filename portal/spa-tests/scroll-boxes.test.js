// Phase 8, RC10 (the code review; the console's B1-2 lesson, FB1): what is placed absolutely - a screen reader's
// `.sr-only` words - stays inside a box that scrolls or clips it only when that box is its containing block. In the
// console "No earlier period" escaped the Trends table's scroll box and the page scrolled 193 px sideways at 320 px.
// The portal's `.table-scroll` boxes scrolled but were not positioned (no `.sr-only` sits in a portal table today -
// nothing stopped one). So every rule of the sheet that makes a box scroll or clip also positions it, as the
// console's (`scrollBoxes.test.js`). jsdom has no layout: the rules are read.
import { CSS } from "./harness.js";

const rules = [...CSS.replace(/\/\*[\s\S]*?\*\//g, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)]
  .map(([, selector, decls]) => ({ selector: selector.trim(), decls }));
const SCROLLS_OR_CLIPS = /(^|[;\s])overflow(-x|-y)?:\s*(auto|scroll|hidden|clip)\b/;
const POSITIONED = /(^|[;\s])position:\s*(relative|absolute|fixed|sticky)\b/;

test("every rule that makes a box scroll or clip also positions it - absolutely placed words stay inside", () => {
  expect(rules.filter((r) => SCROLLS_OR_CLIPS.test(r.decls)).length).toBeGreaterThan(3);      // the reading finds them
  const loose = rules.filter((r) => SCROLLS_OR_CLIPS.test(r.decls) && !POSITIONED.test(r.decls)).map((r) => r.selector);
  expect(loose).toEqual([]);
});

test("the tables' scroll box is one of them", () => {
  const box = rules.find((r) => r.selector === ".table-scroll");
  expect(box.decls).toMatch(SCROLLS_OR_CLIPS);
  expect(box.decls).toMatch(POSITIONED);
});
