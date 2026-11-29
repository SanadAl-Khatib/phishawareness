// Phase 8, B2-7 (the second browser look): an address broke inside a word with room to spare - "sam.rivers@prev|iew.test"
// on the Activity list at 1440 px. `.addr{overflow-wrap:anywhere}`, a rule from before the tables scrolled inside their
// own boxes (item 10a), gave an address a smallest width of one letter, and a table's automatic layout squeezed its
// column to that. Now an address breaks only where it must: `break-word` keeps its whole width in a table - which
// scrolls inside its box when the screen is narrower - and still breaks one that cannot fit a line of a card (the
// sign-in's "Signing in as ..." at 320 px). jsdom has no layout: this reads the sheet and the page's scripts.
import { CSS, SOURCE } from "./harness.js";

const rule = (selector) => {
  const m = CSS.match(new RegExp(`(^|\\n)${selector.replace(/[.*]/g, "\\$&")}\\{([^}]*)\\}`));
  return m ? m[2] : null;
};

test("an address keeps its whole width where it fits, and breaks only a line it cannot fit", () => {
  expect(rule(".addr")).toBe("overflow-wrap:break-word");
  expect(CSS).not.toMatch(/\.addr[^{]*\{[^}]*overflow-wrap:\s*anywhere/);
});

test("every address in a table sits in a box that scrolls sideways - the page itself never does at 320 px", () => {
  const cells = (SOURCE.match(/<td class="addr">/g) || []).length;
  expect(cells).toBeGreaterThan(0);
  const boxed = [...SOURCE.matchAll(/<div class="table-scroll"[^>]*><table>([\s\S]*?)<\/table>/g)]
    .reduce((n, [, table]) => n + (table.match(/<td class="addr">/g) || []).length, 0);
  expect(boxed).toBe(cells);
  expect(rule(".table-scroll")).toMatch(/overflow-x:auto/);
});

test("outside a table an address is in a block of its own lines, where breaking a word that cannot fit still works", () => {
  for (const [, tag] of SOURCE.matchAll(/<(\w+)[^>]*class="addr"/g)) expect(["p", "td"]).toContain(tag);
});
