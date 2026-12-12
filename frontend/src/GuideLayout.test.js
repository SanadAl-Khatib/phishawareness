// Phase 8, the portal plan's item 19 for the console (N1802): the administrators' guide says how the console is laid
// out and used since Phase 8 - the side menu and its fold, the phone's Menu and drawer, the theme, Search, the notes
// that stay until dismissed, a department viewer's views (its section "The console's layout"). Held here to the code
// that sets them - a change there fails here until the guide follows: the folded rail's width, the window widths at
// which the rail folds and becomes a drawer, the two keys kept in the browser; the notes' words, how many are shown,
// F8, what a screen reader hears of F8, and the window height at which the notes join the page's flow; Search's
// Ctrl+K and Cmd+K, its Close and its tap outside, no campaigns for a department viewer. NOT held here (the code
// review's C56b-8 (c) - this header said "each ... key press"): the other keys the section names - the arrow keys and
// Enter in Search, Escape and Tab in the drawer, Skip to content - their own tests hold them, not these words.
// The guide is read as a file, its lines joined.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import process from "node:process";
import { expect, test } from "vitest";
import { THEME_KEY } from "./theme.js";

const root = process.cwd();                                                // run from frontend/
const read = (...path) => readFileSync(join(root, ...path), "utf-8");
const guide = read("..", "docs", "Administration.md").replace(/\s+/g, " ");
const START = "## The console's layout (Phase 8)";
const layout = guide.slice(guide.indexOf(START), guide.indexOf(" ## Management"));
// the one value a pattern finds in a file - none is a failure, named by the pattern
const one = (text, pattern) => {
  const found = text.match(pattern);
  expect(found, String(pattern)).not.toBeNull();
  return found[1];
};

test("the guide has the layout's section, before Management", () => {
  expect(guide.indexOf(START)).toBeGreaterThan(-1);
  expect(guide.indexOf(START)).toBeLessThan(guide.indexOf(" ## Management"));
  expect(layout.length).toBeGreaterThan(1500);
});

test("its widths and the keys it names are the shell's and the theme's", () => {
  const shell = read("src", "shell.js");
  const rail = one(read("src", "styles.css"), /\.shell\.nav-folded \{ grid-template-columns: (\d+)px/);
  expect(layout).toContain(`folds the rail to its icons (${rail} px)`);
  expect(layout).toContain(`a window ${one(shell, /const NARROW = "\(max-width: (\d+)px\)"/)} px wide or narrower `
    + "starts folded");
  expect(layout).toContain(`kept in that browser (\`${one(shell, /const NAV_KEY = "([^"]+)"/)}\`)`);
  expect(layout).toContain(`a window ${one(shell, /const PHONE = "\(max-width: (\d+)px\)"/)} px wide or narrower`);
  expect(layout).toContain(`kept in that browser (\`${THEME_KEY}\`)`);
});

test("its notes are the toasts: three kinds, three at most, F8 and what is heard of it, the short window", () => {
  const notify = read("src", "notify.js");
  for (const words of ["Filters cleared.", "Selection cleared."]) {
    expect(notify).toContain(`say("${words}", undo)`);                  // the toast itself, not the file's comment
    expect(layout).toContain(`"${words}"`);
  }
  expect(notify).toContain("`Exported ${n} selected ${n === 1 ? \"person\" : \"people\"}.`");
  expect(layout).toContain("\"Exported 3 selected people.\"");
  const toasts = read("src", "components", "Toasts.jsx");
  const most = { 3: "three" }[one(toasts, /\nconst MOST = (\d+);/)];
  expect(layout).toContain(`At most ${most} are shown`);
  expect(toasts).toContain('e.key !== "F8"');
  expect(layout).toContain("F8 takes the focus to the Undo shown, else to the newest note's Dismiss");
  // what a screen reader hears of F8 (F5b; N1918 - "Press F8 to reach Dismiss." once on a page's stack) and the height
  // under which the notes are in the page's flow, with no room kept for them (A56-1) - added by the documents'
  // follow-up (DOC2): the guide had neither
  expect(toasts).toContain("`${toast.text} Press F8 to reach Undo.`");
  expect(toasts).toContain("`${toast.text} Press F8 to reach Dismiss.`");
  expect(layout).toContain("\"Press F8 to reach Undo.\"");
  expect(layout).toContain("\"Press F8 to reach Dismiss.\"");
  const short = one(read("src", "styles.css"), /@media \(max-height: (\d+)px\) \{\s*\.toasts \{ position: static;/);
  expect(layout).toContain(`In a window ${short} px tall or less`);
});

// DOC3 (chat 57, C15's N1948 with N1947): a note's × or Undo pressed with the mouse or a finger gives the focus back as
// the keyboard's way does - where it was, else the page's name - without moving the page; never to the page body
test("its notes: a press with the mouse or a finger gives the focus back as the keyboard's does, the page not moved", () => {
  const hooks = read("src", "hooks.js");
  expect(hooks).toMatch(/if \(byPointer\) to\.focus\(\{ preventScroll: true \}\);\s*else to\.focus\(\);/);
  expect(hooks).toMatch(/if \(byPointer\) target\.focus\(\{ preventScroll: true \}\);\s*else target\.focus\(\);/);
  expect(read("src", "components", "Toasts.jsx")).toMatch(/focusBack\(back, \{ byPointer: pointer \}\)/);
  expect(layout).toContain("after either, the focus goes back where it was, or to the page's name. Pressed with the "
    + "mouse or a finger, a note's × or Undo does the same without moving the page.");
});

test("its Search is the palette: Ctrl+K - Cmd+K on a Mac -, its ways out, no campaigns for a department viewer", () => {
  expect(read("src", "App.jsx")).toContain('aria-keyshortcuts="Control+K Meta+K"');
  const palette = read("src", "components", "CommandPalette.jsx");
  expect(palette).toContain("closeOutside");
  expect(palette).toContain(">Close</button>");
  expect(palette).toContain('tenantId && canManage && { key: "campaigns"');
  expect(layout).toContain("Ctrl+K (Cmd+K on a Mac)");
  expect(layout).toContain("Escape, **Close**, Ctrl+K again or a tap outside it closes it");
  expect(layout).toContain("a department viewer is offered pages and people only");
});
