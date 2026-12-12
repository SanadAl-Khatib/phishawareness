// Phase 8, the tidy step: every table of the page sits in a box that scrolls sideways by itself, a region a keyboard
// can reach, named by the heading above it or by its own words (tables.test.js). Its opening tag was written by hand
// nine times; now App.scrollBox makes it, in one place - the same tag as before, its words escaped.
import { loadPortal, unloadPortal } from "./harness.js";

let page;
beforeEach(() => { page = loadPortal(); });
afterEach(() => unloadPortal());

test("named by the heading above it: the tag each table had, the id escaped too", () => {
  expect(page.App.scrollBox({ by: "flagged-h" }))
    .toBe('<div class="table-scroll" role="region" aria-labelledby="flagged-h" tabindex="0">');
  expect(page.App.scrollBox({ by: 'x" onclick="y' }))
    .toBe('<div class="table-scroll" role="region" aria-labelledby="x&quot; onclick=&quot;y" tabindex="0">');
});

test("with no heading: named by its own words, escaped", () => {
  expect(page.App.scrollBox({ label: "Training history" }))
    .toBe('<div class="table-scroll" role="region" aria-label="Training history" tabindex="0">');
  expect(page.App.scrollBox({ label: 'a "b" <c>' }))
    .toBe('<div class="table-scroll" role="region" aria-label="a &quot;b&quot; &lt;c&gt;" tabindex="0">');
});
